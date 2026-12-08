# -*- coding: utf-8 -*-
"""排版与渲染主流程：分页、断行、逐字落笔、事件注入。"""
from __future__ import annotations

import math
import random
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional

from PIL import Image

from . import effects
from .confuse import pick_wrong
from .fonts import FontBook
from .glyph import ink_ports, render_glyph
from .settings import NO_LINE_START, Settings


class HandwritingError(RuntimeError):
    pass


@dataclass
class RenderResult:
    pages: List[Image.Image]
    stats: Dict[str, int]


def _prepare_text(text: str) -> str:
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.rstrip() for ln in text.split("\n")]
    while lines and not lines[0].strip():
        lines.pop(0)
    while lines and not lines[-1].strip():
        lines.pop()
    # 连续空行只保留一个
    out: List[str] = []
    for ln in lines:
        if not ln.strip() and out and not out[-1].strip():
            continue
        out.append(ln)
    return "\n".join(out)


_PUNCT = set("，。、；：？！…—·（）《》【】“”‘’\"'.,;:?!)(")


def _connectable(ch: str) -> bool:
    return _is_cjk(ch) and ch not in _PUNCT and len(ch) == 1


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return (0x3400 <= o <= 0x9FFF or 0xF900 <= o <= 0xFAFF
            or 0x3000 <= o <= 0x303F or 0xFF00 <= o <= 0xFF65)


def _rgb(color: str):
    color = color.lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    try:
        return tuple(int(color[i:i + 2], 16) for i in (0, 2, 4)) + (255,)
    except Exception:
        return (23, 24, 28, 255)


class _Style:
    """同一种字体连续书写的一段，共享手感参数。"""

    __slots__ = ("face_idx", "size_bias", "slant", "squeeze", "ink_scale", "lut")

    def __init__(self, face_idx: int, rng: random.Random, st: Settings, base_slant: float = 0.0):
        self.face_idx = face_idx
        self.size_bias = 1.0 + rng.gauss(0.0, st.font_scale_jitter)
        self.slant = base_slant + rng.gauss(0.0, st.slant_jitter)
        self.squeeze = 1.0 + rng.gauss(0.0, 0.025)
        self.ink_scale = min(1.0, max(0.55, 1.0 + rng.gauss(0.0, 0.06)))
        k = max(0.0, min(1.0, st.ink_alpha * self.ink_scale))
        # 落笔力度：对覆盖率做 gamma 压缩，让笔画边缘的半透明像素也更实
        g = 1.0 / max(0.25, float(st.ink_gain))
        self.lut = [min(255, int(round(255.0 * ((v / 255.0) ** g) * k))) for v in range(256)]


def _plan_events(text: str, st: Settings, rng: random.Random) -> Dict[int, str]:
    """按每 N 字一处规划瑕疵位置。"""
    events: Dict[int, str] = {}
    if st.error_every is None or st.error_every <= 0:
        return events
    step = max(12, int(st.error_every))
    n = len(text)
    for base in range(0, n, step):
        hi = min(base + step, n)
        if hi - base < 5:
            continue
        # 避开换行和标点
        for _ in range(12):
            pos = rng.randrange(base, hi)
            ch = text[pos]
            if ch not in "\n\r \u3000" and ch not in NO_LINE_START:
                break
        else:
            continue
        kind = "wrong" if rng.random() < st.wrong_ratio else "blot"
        events[pos] = kind
    return events


def render(
    text: str,
    settings: Settings,
    background: Image.Image,
    *,
    max_pages: Optional[int] = None,
    progress: Optional[Callable[[int, int, int], None]] = None,
    should_stop: Optional[Callable[[], bool]] = None,
) -> RenderResult:
    """渲染整段文字，返回各页图像。"""
    st = settings
    text = _prepare_text(text)
    if not text:
        raise HandwritingError("文本为空")

    if not st.font_paths:
        raise HandwritingError("没有选择字体")

    book = FontBook(st.font_paths)
    if not book.faces:
        raise HandwritingError("字体文件不存在或无法读取")

    if st.font_size < 6:
        raise HandwritingError("字号太小")
    if st.line_spacing < st.font_size * 0.98:
        raise HandwritingError("行间距不能小于字号，否则会写成一团")

    rng = random.Random(st.seed)

    base_bg = background.convert("RGB")
    W, H = base_bg.size
    if W - st.left_margin - st.right_margin < st.font_size:
        raise HandwritingError("左右边距太大，页面放不下字")
    if H - st.top_margin - st.bottom_margin < st.font_size:
        raise HandwritingError("上下边距太大，页面放不下字")

    # 每个字偏好的字体
    seg_map = book.segments(text, st.switch_min, st.switch_max, rng)
    if not seg_map:
        raise HandwritingError("字体池为空")

    styles: Dict[int, _Style] = {}
    events = _plan_events(text, st, rng)
    ink_color = _rgb(st.ink_color)
    pen_px = st.pen_px(W)
    gsq = max(0.45, min(1.3, st.glyph_squeeze))
    doc_slant = st.slant_base + rng.gauss(0.0, 0.012)

    pages: List[Image.Image] = []
    stats = {"chars": 0, "corrections": 0, "blots": 0, "fallback": 0}

    idx = 0
    n = len(text)
    page_no = 0
    prev_pen = {"ok": False}

    while idx < n and (max_pages is None or page_no < max_pages):
        if should_stop and should_stop():
            break
        ink = Image.new("RGBA", (W, H), (0, 0, 0, 0))

        # 每页附加墨点
        for _ in range(max(0, int(st.extra_blots_per_page))):
            bx = rng.uniform(st.left_margin, W - st.right_margin)
            by = rng.uniform(st.top_margin, H - st.bottom_margin)
            effects.stamp_blob(
                ink, bx, by, st.font_size * rng.uniform(0.045, 0.12), rng,
                st.ink_color, alpha=rng.uniform(0.55, 0.85),
                stretch=(rng.uniform(0.8, 1.4), rng.uniform(0.7, 1.2)),
            )
            stats["blots"] += 1

        prev_pen = {"ok": False}
        line_i = 0
        drift = 0.0
        para_start = True
        broke_for_page = False

        while idx < n:
            line_top = st.top_margin + line_i * st.line_spacing + drift
            if line_top + st.font_size > H - st.bottom_margin + 1e-6:
                broke_for_page = True
                break
            baseline = line_top + st.font_size
            slope = rng.gauss(0.0, st.line_slope_sigma)
            usable_w = max(1.0, W - st.left_margin - st.right_margin)
            wave_len = usable_w * rng.uniform(0.7, 1.5)
            wave_ph = rng.uniform(0.0, math.tau)
            wander = 0.0

            x = st.left_margin + rng.gauss(0.0, st.font_size * 0.045)
            if para_start and st.indent_chars > 0:
                x += st.indent_chars * st.font_size + rng.gauss(0.0, st.font_size * 0.05)

            chars_in_line = 0
            while idx < n:
                ch = text[idx]
                if ch == "\n":
                    idx += 1
                    para_start = True
                    prev_pen = {"ok": False}
                    break
                if ch in " \t\u3000" and chars_in_line == 0:
                    idx += 1
                    continue

                face_idx = seg_map[idx] if idx < len(seg_map) else 0
                face_idx = min(face_idx, len(book.faces) - 1)
                style = styles.get(face_idx)
                if style is None:
                    style = _Style(face_idx, rng, st, doc_slant)
                    styles[face_idx] = style
                sq = style.squeeze * gsq

                prefer = book.faces[face_idx]
                face = book.resolve(ch, prefer)
                if face is None:
                    stats["fallback"] += 1
                    idx += 1
                    continue
                if face is not prefer:
                    stats["fallback"] += 1

                size = int(round(st.font_size * style.size_bias +
                                 rng.gauss(0.0, st.font_size_sigma)))
                size = max(6, min(size, int(st.line_spacing * 1.3)))
                font = face.font(size)
                try:
                    # getbbox 返回排版盒，仅用于估算换行
                    adv = font.getlength(ch) * 0.88 * sq + st.word_spacing
                except Exception:
                    idx += 1
                    continue

                limit = W - st.right_margin
                if x + adv > limit and chars_in_line > 0:
                    # 标点悬挂在行尾
                    if ch in NO_LINE_START and x + adv <= limit + st.font_size * 0.8:
                        pass
                    else:
                        break

                wander += rng.gauss(0.0, st.font_size * 0.02)
                wander = max(-st.font_size * 0.08, min(st.font_size * 0.08, wander))
                wave = st.line_wave * st.font_size * math.sin(
                    math.tau * (x - st.left_margin) / wave_len + wave_ph)
                y = baseline + slope * (x - st.left_margin) / usable_w + wave + wander
                y += rng.gauss(0.0, st.perturb_y_sigma * 0.22)

                event = events.get(idx)
                if event == "wrong":
                    # 先写错字再划掉
                    wrong = pick_wrong(ch, rng, text[max(0, idx - 12):idx + 12])
                    wface = book.resolve(wrong, face) or face
                    wsize = max(6, int(size * rng.uniform(0.96, 1.06)))
                    wg = render_glyph(
                        wrong, wface, wsize, rng,
                        theta_sigma=st.perturb_theta_sigma,
                        x_sigma=st.perturb_x_sigma,
                        y_sigma=st.perturb_y_sigma,
                        slant=style.slant, squeeze=sq,
                        pen_px=pen_px,
                        rot_sigma=st.char_rot_sigma,
                        width_jitter=st.stroke_width_jitter,
                        dark_jitter=st.stroke_dark_jitter,
                    )
                    if wg is not None:
                        _stamp(ink, wg, x, y, ink_color, style.lut)
                        ib = wg.mask.getbbox()
                        if ib:
                            # 只划这个字
                            box = (x + wg.dx + ib[0], y + wg.dy + ib[1],
                                   x + wg.dx + ib[2], y + wg.dy + ib[3])
                            effects.draw_strike(ink, box, rng, st.ink_color,
                                                st.font_size, st.strike_twice_ratio,
                                                pen_px=pen_px)
                        stats["corrections"] += 1
                        # 划掉后在旁边重写
                        x += wg.advance * rng.uniform(0.96, 1.04)

                dry = st.dry_prob if rng.random() < st.dry_prob else 0.0
                bleed = st.bleed_prob if rng.random() < st.bleed_prob else 0.0
                g = render_glyph(
                    ch, face, size, rng,
                    theta_sigma=st.perturb_theta_sigma,
                    x_sigma=st.perturb_x_sigma,
                    y_sigma=st.perturb_y_sigma,
                    slant=style.slant, squeeze=sq,
                    bleed=bleed, dry=dry, pen_px=pen_px,
                    rot_sigma=st.char_rot_sigma,
                    width_jitter=st.stroke_width_jitter,
                    dark_jitter=st.stroke_dark_jitter,
                )
                if g is None:
                    idx += 1
                    continue
                _stamp(ink, g, x, y, ink_color, style.lut)
                stats["chars"] += 1
                chars_in_line += 1
                para_start = False

                # 牵丝：仅限同一段字体、同一行的相邻两字
                ports = ink_ports(g.mask)
                if ports:
                    entry_pt = (x + g.dx + ports[0][0], y + g.dy + ports[0][1])
                    exit_pt = (x + g.dx + ports[1][0], y + g.dy + ports[1][1])
                    if (prev_pen.get("ok") and prev_pen.get("idx") == idx - 1
                            and prev_pen.get("face") == face_idx
                            and _connectable(ch)
                            and rng.random() < st.connect_prob):
                        gap = entry_pt[0] - prev_pen["exit"][0]
                        dy = abs(entry_pt[1] - prev_pen["exit"][1])
                        if -st.font_size * 0.06 < gap < st.font_size * 0.28 \
                                and dy < st.font_size * 0.42:
                            effects.draw_connector(
                                ink, prev_pen["exit"], entry_pt,
                                max(pen_px * 0.42, st.font_size * st.connect_width),
                                st.connect_alpha, rng, st.ink_color,
                            )
                    prev_pen = {"ok": _connectable(ch), "idx": idx,
                                "face": face_idx, "exit": exit_pt}
                else:
                    prev_pen = {"ok": False}

                # 按墨迹宽度推进
                bbox_ink = g.mask.getbbox()
                if bbox_ink and ch in _PUNCT:
                    adv = (bbox_ink[2] - bbox_ink[0]) + st.word_spacing
                elif bbox_ink and _is_cjk(ch) and ch not in "…—·":
                    em = font.getlength(ch)
                    ink_w = bbox_ink[2] - bbox_ink[0]
                    adv = max(ink_w, em * 0.88 * sq) + st.word_spacing
                else:
                    adv = font.getlength(ch) * sq + st.word_spacing

                if event == "blot":
                    bx = x + adv * rng.uniform(0.2, 0.8)
                    by = y - st.font_size * rng.uniform(0.05, 0.55)
                    effects.stamp_blob(
                        ink, bx, by, st.font_size * rng.uniform(0.035, 0.11), rng,
                        st.ink_color, alpha=rng.uniform(0.6, 0.92),
                        stretch=(rng.uniform(0.8, 1.5), rng.uniform(0.75, 1.25)),
                    )
                    stats["blots"] += 1

                x += adv + rng.gauss(0.0, st.word_spacing_sigma)
                idx += 1

                if progress and stats["chars"] % 25 == 0:
                    progress(idx, n, page_no)

            if idx >= n:
                break
            # 换行
            line_i += 1
            drift += rng.gauss(0.0, st.line_drift)
            # 漂移收敛，避免脱离纸上的横线
            drift = max(-st.font_size * 0.28, min(st.font_size * 0.28, drift))
            if st.line_spacing_sigma:
                drift += rng.gauss(0.0, st.line_spacing_sigma)

        # 合成整页
        canvas = Image.alpha_composite(base_bg.convert("RGBA"), ink).convert("RGB")
        if st.paper_noise > 0:
            canvas = effects.apply_paper_texture(canvas, st.paper_noise, rng)
        if st.vignette > 0:
            canvas = effects.apply_vignette(canvas, st.vignette, rng)
        if abs(st.scan_tilt) > 0.05:
            canvas = effects.apply_scan_tilt(canvas, st.scan_tilt, rng)
        pages.append(canvas)
        page_no += 1

        if progress:
            progress(idx, n, page_no - 1)
        if not broke_for_page:
            break
        if max_pages is not None and page_no >= max_pages:
            break

    return RenderResult(pages=pages, stats=stats)


def _stamp(ink: Image.Image, glyph, x: float, y: float, color, lut) -> None:
    mask = glyph.mask
    if lut is not None:
        mask = mask.point(lut)
    solid = Image.new("RGBA", mask.size, color)
    ink.paste(solid, (int(round(x + glyph.dx)), int(round(y + glyph.dy))), mask)
