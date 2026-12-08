# -*- coding: utf-8 -*-
"""墨点、涂改划线、牵丝、纸张质感。"""
from __future__ import annotations

import math
import random
from typing import List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter


def _rgba(color: str, alpha: int = 255) -> Tuple[int, int, int, int]:
    color = color.lstrip("#")
    if len(color) == 3:
        color = "".join(c * 2 for c in color)
    r, g, b = (int(color[i:i + 2], 16) for i in (0, 2, 4))
    return (r, g, b, alpha)


def make_blob_mask(radius: float, rng: random.Random, ss: int = 3) -> Image.Image:
    """不规则墨团，3 倍超采样后缩回。"""
    radius = max(1.5, radius)
    size = max(8, int(radius * 2 * ss * 1.6))
    im = Image.new("L", (size, size), 0)
    d = ImageDraw.Draw(im)
    cx = cy = size / 2.0

    for _ in range(rng.randint(4, 8)):
        ox = rng.gauss(0, radius * 0.26) * ss
        oy = rng.gauss(0, radius * 0.26) * ss
        rr = radius * rng.uniform(0.40, 0.80) * ss
        sx = rr * rng.uniform(0.85, 1.25)
        sy = rr * rng.uniform(0.70, 1.15)
        d.ellipse([cx + ox - sx, cy + oy - sy, cx + ox + sx, cy + oy + sy], fill=255)

    for _ in range(rng.randint(1, 5)):
        ang = rng.uniform(0, math.tau)
        dist = radius * rng.uniform(0.85, 1.45) * ss
        rr = radius * rng.uniform(0.05, 0.15) * ss
        px = cx + math.cos(ang) * dist
        py = cy + math.sin(ang) * dist
        d.ellipse([px - rr, py - rr, px + rr, py + rr], fill=255)

    out = im.resize((size // ss, size // ss), Image.LANCZOS)
    return out.filter(ImageFilter.GaussianBlur(max(0.4, radius * 0.06)))


def stamp_blob(layer: Image.Image, x: float, y: float, radius: float,
               rng: random.Random, color: str, alpha: float = 0.85,
               stretch: Tuple[float, float] = (1.0, 1.0)) -> None:
    mask = make_blob_mask(radius, rng)
    if stretch != (1.0, 1.0):
        w = max(1, int(mask.width * stretch[0]))
        h = max(1, int(mask.height * stretch[1]))
        mask = mask.resize((w, h), Image.BILINEAR)
    if alpha < 0.999:
        k = int(round(alpha * 255))
        mask = mask.point([int(v * k / 255) for v in range(256)])
    solid = Image.new("RGBA", mask.size, _rgba(color))
    layer.paste(solid, (int(x - mask.width / 2), int(y - mask.height / 2)), mask)


def draw_strike(layer: Image.Image, box: Sequence[float], rng: random.Random,
                color: str, font_size: float, twice_ratio: float = 0.35,
                pen_px: float = 0.0) -> None:
    """在 box 范围内画一道（必要时两道）略斜的横线。"""
    x0, y0, x1, y1 = box
    cy = (y0 + y1) / 2.0
    thick = max(2, int(round(max(font_size * 0.062, pen_px * 1.25))))

    passes = 2 if rng.random() < twice_ratio else 1
    for p in range(passes):
        tilt = rng.uniform(-0.10, 0.07)
        sx = x0 - font_size * rng.uniform(0.10, 0.20)
        ex = x1 + font_size * rng.uniform(0.06, 0.18)
        max_len = font_size * 1.18
        if ex - sx > max_len:
            mid = (sx + ex) / 2.0
            sx, ex = mid - max_len / 2.0, mid + max_len / 2.0
        jitter_y = font_size * 0.012
        pts: List[Tuple[float, float]] = []
        steps = max(4, int((ex - sx) / max(2.0, font_size * 0.18)))
        mid = (sx + ex) / 2.0
        for i in range(steps + 1):
            t = i / steps
            x = sx + (ex - sx) * t
            y = cy + 0.02 * font_size + tilt * (x - mid) + rng.gauss(0, jitter_y)
            y += math.sin(t * math.pi) * font_size * 0.012
            pts.append((x, y))
        if p == 1:
            shift = font_size * rng.uniform(0.05, 0.11)
            pts = [(x, y + shift) for (x, y) in pts]
        draw = ImageDraw.Draw(layer)
        draw.line(pts, fill=_rgba(color, 235), width=thick, joint="curve")
        for (px, py) in (pts[0], pts[-1]):
            draw.ellipse([px - thick / 2, py - thick / 2, px + thick / 2, py + thick / 2],
                         fill=_rgba(color, 235))


def draw_connector(layer: Image.Image, p0, p1, width: float, alpha: float,
                   rng: random.Random, color: str) -> None:
    """沿贝塞尔曲线刷一串半径/浓度变化的圆点，形成中间细的牵丝。"""
    x0, y0 = p0
    x1, y1 = p1
    dist = math.hypot(x1 - x0, y1 - y0)
    if dist < 0.8:
        return
    width = max(0.8, width)
    pad = int(width * 4) + 2
    bx0 = int(min(x0, x1)) - pad
    by0 = int(min(y0, y1)) - pad
    bx1 = int(max(x0, x1)) + pad
    by1 = int(max(y0, y1)) + pad
    bw, bh = bx1 - bx0, by1 - by0
    if bw < 2 or bh < 2:
        return

    tile = Image.new("L", (bw, bh), 0)
    d = ImageDraw.Draw(tile)

    mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    nx, ny = -(y1 - y0) / dist, (x1 - x0) / dist
    bend = rng.uniform(-0.18, 0.18) * dist
    cx, cy = mx + nx * bend, my + ny * bend

    steps = max(8, int(dist / 2.0))
    for i in range(steps + 1):
        t = i / steps
        px = (1 - t) ** 2 * x0 + 2 * (1 - t) * t * cx + t * t * x1 - bx0
        py = (1 - t) ** 2 * y0 + 2 * (1 - t) * t * cy + t * t * y1 - by0
        belt = math.sin(math.pi * t) ** 0.6
        r = max(0.55, width * 0.5 * (0.34 + 0.66 * belt))
        v = int(255 * (0.40 + 0.60 * belt))
        d.ellipse([px - r, py - r, px + r, py + r], fill=v)

    tile = tile.filter(ImageFilter.GaussianBlur(max(0.4, width * 0.22)))
    k = max(0.0, min(1.0, alpha))
    tile = tile.point([int(v * k) for v in range(256)])
    layer.paste(Image.new("RGBA", tile.size, _rgba(color)), (bx0, by0), tile)


def apply_paper_texture(img: Image.Image, amount: float, rng: random.Random) -> Image.Image:
    """细颗粒 + 低频光照，全部走 C 层 add，整页约 50ms。"""
    if amount <= 0:
        return img
    w, h = img.size
    rng_np = np.random.default_rng(rng.randrange(1 << 30))
    out = img.convert("RGB")

    gw, gh = max(2, w // 2), max(2, h // 2)
    grain = rng_np.integers(0, 256, (gh, gw), dtype=np.uint8)
    g = Image.fromarray(grain, "L").resize((w, h), Image.NEAREST)
    k = amount * 255.0 * 0.30 / 128.0
    g = g.point([max(0, min(255, 128 + int((v - 128) * k))) for v in range(256)])
    out = ImageChops.add(out, Image.merge("RGB", (g, g, g)), 1.0, -128)

    sw, sh = max(2, w // 96), max(2, h // 96)
    small = rng_np.normal(0, 1, (sh, sw)).astype(np.float32)
    field = Image.fromarray(
        ((small - small.min()) / (np.ptp(small) + 1e-6) * 255).astype(np.uint8), "L"
    ).resize((w, h), Image.BICUBIC)
    amp = amount * 255.0 * 0.22
    field = field.point([max(0, min(255, 128 + int((v - 127.5) * amp / 127.5)))
                         for v in range(256)])
    return ImageChops.add(out, Image.merge("RGB", (field, field, field)), 1.0, -128)


def apply_vignette(img: Image.Image, strength: float, rng: random.Random) -> Image.Image:
    if strength <= 0:
        return img
    w, h = img.size
    sw, sh = max(8, w // 8), max(8, h // 8)
    yy, xx = np.mgrid[0:sh, 0:sw].astype(np.float32)
    cx, cy = sw / 2.0, sh / 2.0
    r = np.sqrt(((xx - cx) / cx) ** 2 + ((yy - cy) / cy) ** 2) / math.sqrt(2)
    mask = 1.0 - strength * np.clip(r, 0, 1) ** 2.2
    side = 1.0 - strength * 0.35 * np.clip(xx / sw, 0, 1) * rng.uniform(0.4, 1.0)
    m = np.clip(mask * side, 0, 1)
    mimg = Image.fromarray((m * 255).astype(np.uint8), "L").resize((w, h), Image.BICUBIC)
    return ImageChops.multiply(img.convert("RGB"), Image.merge("RGB", (mimg, mimg, mimg)))


def apply_scan_tilt(img: Image.Image, degrees: float, rng: random.Random,
                    background: str = "#ffffff") -> Image.Image:
    if abs(degrees) < 0.05:
        return img
    w, h = img.size
    scale = 1.0 + abs(degrees) / 45.0 + 0.012
    big = img.resize((int(w * scale), int(h * scale)), Image.BICUBIC)
    rot = big.rotate(degrees, resample=Image.BICUBIC, expand=False, fillcolor=background)
    left = (rot.width - w) // 2
    top = (rot.height - h) // 2
    return rot.crop((left, top, left + w, top + h))
