# -*- coding: utf-8 -*-
"""单字渲染：按连通笔画拆分，逐笔旋转位移后重新合成。"""
from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _label_components(binary: np.ndarray) -> Tuple[np.ndarray, Dict[int, List[int]]]:
    """4 连通域标记，返回 (标签图, {标签: [x0, y0, x1, y1]})。

    按行行程做并查集，避免逐像素循环。
    """
    h, w = binary.shape
    empty: Dict[int, List[int]] = {}
    if not binary.any():
        return np.zeros((h, w), np.int32), empty

    padded = np.zeros((h, w + 2), dtype=np.int8)
    padded[:, 1:w + 1] = binary
    diff = np.diff(padded, axis=1)
    flat = np.flatnonzero(diff.ravel())
    if flat.size == 0:
        return np.zeros((h, w), np.int32), empty
    rows = (flat // (w + 1)).astype(np.int32)
    cols = (flat % (w + 1)).astype(np.int32)

    uniq_rows, counts = np.unique(rows, return_counts=True)
    start_r: List[int] = []
    start_c: List[int] = []
    end_c: List[int] = []
    ptr = 0
    for r, c in zip(uniq_rows, counts):
        seg = cols[ptr:ptr + c]
        for k in range(0, int(c), 2):
            start_r.append(int(r))
            start_c.append(int(seg[k]))
            end_c.append(int(seg[k + 1]))
        ptr += int(c)

    n = len(start_r)
    parent = list(range(n))

    def find(a: int) -> int:
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    row_runs: Dict[int, List[int]] = {}
    for i, r in enumerate(start_r):
        row_runs.setdefault(r, []).append(i)

    for r in sorted(row_runs):
        prev = row_runs.get(r - 1)
        if not prev:
            continue
        cur = row_runs[r]
        i = j = 0
        while i < len(prev) and j < len(cur):
            a, b = prev[i], cur[j]
            if start_c[a] < end_c[b] and start_c[b] < end_c[a]:
                union(a, b)
            if end_c[a] < end_c[b]:
                i += 1
            else:
                j += 1

    labels = np.zeros((h, w), np.int32)
    boxes: Dict[int, List[int]] = {}
    for i in range(n):
        lab = find(i) + 1
        labels[start_r[i], start_c[i]:end_c[i]] = lab
        box = boxes.get(lab)
        if box is None:
            boxes[lab] = [start_c[i], start_r[i], end_c[i], start_r[i] + 1]
        else:
            if start_c[i] < box[0]:
                box[0] = start_c[i]
            if end_c[i] > box[2]:
                box[2] = end_c[i]
            if start_r[i] + 1 > box[3]:
                box[3] = start_r[i] + 1
    return labels, boxes


def _translate(img: Image.Image, dx: int, dy: int) -> Image.Image:
    if dx == 0 and dy == 0:
        return img
    out = Image.new("L", img.size, 0)
    out.paste(img, (dx, dy))
    return out


def _paste_lighten(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    w = min(src.width - sx0, dst.width - dx0)
    h = min(src.height - sy0, dst.height - dy0)
    if w <= 0 or h <= 0:
        return
    region = dst.crop((dx0, dy0, dx0 + w, dy0 + h))
    patch = src.crop((sx0, sy0, sx0 + w, sy0 + h))
    dst.paste(ImageChops.lighter(region, patch), (dx0, dy0))


class Glyph:
    __slots__ = ("mask", "dx", "dy", "advance")

    def __init__(self, mask: Image.Image, dx: float, dy: float, advance: float):
        self.mask = mask
        self.dx = dx
        self.dy = dy
        self.advance = advance


def render_glyph(
    char: str,
    face,
    size: int,
    rng: random.Random,
    *,
    theta_sigma: float = 0.05,
    x_sigma: float = 3.0,
    y_sigma: float = 3.0,
    slant: float = 0.0,
    squeeze: float = 1.0,
    bleed: float = 0.0,
    dry: float = 0.0,
    pen_px: float = 0.0,
    pad_ratio: float = 0.20,
    rot_sigma: float = 0.0,
    width_jitter: float = 0.0,
    dark_jitter: float = 0.0,
) -> Optional[Glyph]:
    font = face.font(size)
    stroke_w = 0
    if pen_px and pen_px > 0:
        pen_px = max(pen_px, 1.3)
        # 字形笔画约占字号 4.2%，差值用描边补
        stroke_w = int(round(max(0.0, pen_px - size * 0.042) / 2.0))
        stroke_w = max(0, min(stroke_w, 4))
    try:
        bbox = font.getbbox(char, anchor="ls", stroke_width=stroke_w)
        advance = float(font.getlength(char))
    except Exception:
        return None
    left, top, right, bottom = bbox
    gw, gh = right - left, bottom - top
    if gw <= 0 or gh <= 0:
        return Glyph(Image.new("L", (1, 1), 0), 0, 0, max(advance, size * 0.35))

    pad = max(3, int(size * pad_ratio))
    extra = int(abs(slant) * (gh + pad * 2))
    canvas_w = int(gw + pad * 2 + extra)
    canvas_h = int(gh + pad * 2)

    mask = Image.new("L", (canvas_w, canvas_h), 0)
    draw = ImageDraw.Draw(mask)
    draw.text((pad - left + extra // 2, pad - top), char, font=font,
              anchor="ls", fill=255, stroke_width=stroke_w, stroke_fill=255)

    arr = np.asarray(mask)
    labels, boxes = _label_components(arr > 32)

    if len(boxes) <= 1:
        out = _translate(mask, int(round(rng.gauss(0, x_sigma))),
                         int(round(rng.gauss(0, y_sigma))))
        if theta_sigma > 1e-6:
            angle = rng.gauss(0.0, math.degrees(theta_sigma))
            if abs(angle) > 0.15:
                out = out.rotate(angle, resample=Image.BICUBIC, expand=False,
                                 center=(canvas_w / 2, canvas_h / 2), fillcolor=0)
    else:
        out = Image.new("L", (canvas_w, canvas_h), 0)
        for lab, (x0, y0, x1, y1) in boxes.items():
            sub_labels = labels[y0:y1, x0:x1]
            sub_alpha = arr[y0:y1, x0:x1]
            piece = np.where(sub_labels == lab, sub_alpha, 0).astype(np.uint8)
            if piece.max() == 0:
                continue

            # 笔压：每一笔的粗细和浓淡略有差别
            if dark_jitter > 0 or width_jitter > 0:
                a = piece.astype(np.float32)
                if dark_jitter > 0:
                    a = a * (1.0 + rng.gauss(0.0, dark_jitter))
                if width_jitter > 0:
                    d = rng.gauss(0.0, width_jitter)
                    if abs(d) > 0.06:
                        gamma = max(0.55, min(1.5, 1.0 + d * 1.1))
                        a = 255.0 * np.power(np.clip(a / 255.0, 0.0, 1.0), gamma)
                piece = np.clip(a, 0, 255).astype(np.uint8)

            img = Image.fromarray(piece, "L")

            angle = rng.gauss(0.0, math.degrees(theta_sigma)) if theta_sigma else 0.0
            if abs(angle) > 0.2:
                img = img.rotate(angle, resample=Image.BICUBIC, expand=True, fillcolor=0)

            cx = x0 + (x1 - x0) / 2.0
            cy = y0 + (y1 - y0) / 2.0
            px = cx - img.width / 2.0 + rng.gauss(0, x_sigma)
            py = cy - img.height / 2.0 + rng.gauss(0, y_sigma)
            _paste_lighten(out, img, int(round(px)), int(round(py)))

    if abs(slant) > 1e-4:
        k = slant
        out = out.transform(out.size, Image.AFFINE,
                            (1, k, -k * out.height, 0, 1, 0),
                            resample=Image.BILINEAR)

    if abs(squeeze - 1.0) > 0.004:
        new_w = max(1, int(round(out.width * squeeze)))
        out = out.resize((new_w, out.height), Image.BILINEAR)

    if bleed > 0.02:
        radius = max(0.6, size * 0.012 * (0.6 + bleed))
        blurred = out.filter(ImageFilter.GaussianBlur(radius))
        out = ImageChops.lighter(out, blurred)
        out = out.filter(ImageFilter.GaussianBlur(radius * 0.35))

    if dry > 0.02:
        a = np.asarray(out).astype(np.float32)
        noise = np.random.default_rng(rng.randrange(1 << 30)).random(a.shape)
        a = np.where(noise < dry * 0.25, a * 0.2, a)
        out = Image.fromarray(a.astype(np.uint8), "L")

    dx = left - pad - extra // 2
    dy = top - pad
    if rot_sigma > 1e-6:
        ang = rng.gauss(0.0, math.degrees(rot_sigma))
        if abs(ang) > 0.08:
            w0, h0 = out.size
            out = out.rotate(ang, resample=Image.BICUBIC, expand=True, fillcolor=0)
            dx -= (out.width - w0) / 2.0
            dy -= (out.height - h0) / 2.0
    return Glyph(out, dx, dy, advance)


def ink_ports(mask: Image.Image):
    """返回 (入口, 出口)：最左、最右一列墨迹的中点，供连笔定位。"""
    a = np.asarray(mask)
    if a.size == 0:
        return None
    cols = a.max(axis=0)
    idx = np.flatnonzero(cols)
    if idx.size == 0:
        return None
    xr = int(idx[-1])
    xl = int(idx[0])
    yr = float(np.flatnonzero(a[:, xr]).mean())
    yl = float(np.flatnonzero(a[:, xl]).mean())
    return (float(xl), yl), (float(xr), yr)
