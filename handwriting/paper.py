# -*- coding: utf-8 -*-
"""底图载入、印刷横线检测、空白 A4 生成。"""
from __future__ import annotations

import math
import os
from typing import Optional, Tuple

import numpy as np
import random

from PIL import Image, ImageOps


def load_background(path: str, upscale_below: int = 1400,
                    downscale_above: int = 3600) -> Image.Image:
    """读入背景图，过小的放大到 1600 宽，过大的缩到 3000 宽。"""
    img = Image.open(path)
    img = ImageOps.exif_transpose(img)
    img = img.convert("RGB")
    w = img.width
    target = None
    if w < upscale_below:
        target = 1600
    elif w > downscale_above:
        target = 3000
    if target:
        scale = target / w
        img = img.resize((max(1, int(img.width * scale)), max(1, int(img.height * scale))),
                         Image.LANCZOS)
    return img


def _to_gray_array(img: Image.Image, max_side: int = 1100) -> Tuple[np.ndarray, float]:
    w, h = img.size
    s = max_side / max(w, h)
    if s < 1.0:
        img = img.resize((max(1, int(w * s)), max(1, int(h * s))), Image.BILINEAR)
    else:
        s = 1.0
    return np.asarray(img.convert("L"), dtype=np.float32), s


def detect_rules(img: Image.Image, min_strength: float = 8.0) -> Optional[dict]:
    """检测印刷横线，返回 {spacing, first, strength}，没有横线返回 None。"""
    gray, scale = _to_gray_array(img)
    h, w = gray.shape
    if h < 60 or w < 40:
        return None

    dark = 255.0 - gray
    row = dark.mean(axis=1)

    m0, m1 = int(h * 0.06), int(h * 0.94)
    seg = row[m0:m1]
    if seg.size < 40:
        return None

    # 去趋势
    win = max(9, int(seg.size / 8) | 1)
    kernel = np.ones(win, dtype=np.float32) / win
    trend = np.convolve(seg, kernel, mode="same")
    sig = seg - trend
    sig = sig - sig.mean()

    spec = np.abs(np.fft.rfft(sig))
    freqs = np.fft.rfftfreq(sig.size)
    with np.errstate(divide="ignore"):
        periods = 1.0 / np.maximum(freqs, 1e-9)
    valid = (periods >= sig.size / 90.0) & (periods <= sig.size / 6.0)
    if not valid.any():
        return None
    masked = np.where(valid, spec, 0.0)
    k = int(np.argmax(masked))
    strength = float(masked[k] / (np.median(spec[valid]) + 1e-9))
    if strength < min_strength:
        return None
    p0 = float(periods[k])
    if not (3.0 < p0 < sig.size):
        return None

    # 细调周期与相位
    idx_all = np.arange(sig.size)
    best = (-1e9, p0, 0.0)
    for p in np.arange(p0 * 0.965, p0 * 1.035, max(0.05, p0 * 0.004)):
        if p < 3:
            continue
        for off in np.arange(0.0, p, max(0.5, p / 70.0)):
            ys = off + p * np.arange(int((sig.size - off) / p) + 1)
            yi = ys.astype(int)
            yi = yi[(yi >= 0) & (yi < sig.size)]
            if yi.size < 4:
                continue
            score = float(sig[yi].mean())

            if score > best[0]:
                best = (score, float(p), float(off))

    score, period, offset = best
    if score <= 0:
        return None

    # 校验：线位置应明显更暗
    ys = offset + period * np.arange(int((sig.size - offset) / period) + 1)
    yi = np.clip(ys.astype(int), 0, sig.size - 1)
    line_dark = float(seg[yi].mean())
    global_dark = float(seg.mean())
    if line_dark - global_dark < 1.2:
        return None

    spacing = period / scale
    first = (offset + m0) / scale
    if spacing < 8:
        return None
    # 相位折回到顶部第一条线
    img_h = gray.shape[0] / scale
    first = first - math.floor(first / spacing) * spacing
    while first < img_h * 0.03:
        first += spacing
    return {"spacing": float(spacing), "first": float(first), "strength": strength}


def resolve_background(base_dir: str, name: str) -> Optional[str]:
    """在 Background 目录里按名字找图（不带扩展名）。"""
    folder = os.path.join(base_dir, "Background")
    if not os.path.isdir(folder):
        return None
    for ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
        p = os.path.join(folder, name + ext)
        if os.path.exists(p):
            return p
    return None


def list_backgrounds(base_dir: str):
    folder = os.path.join(base_dir, "Background")
    if not os.path.isdir(folder):
        return []
    out = []
    for f in sorted(os.listdir(folder)):
        if os.path.splitext(f)[1].lower() in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
            out.append(os.path.splitext(f)[0])
    return out

def make_blank_paper(width: int = 2480, height: int = 3508,
                     color=(253, 252, 249), seed: int = 0) -> Image.Image:
    """生成 2480×3508（A4 300dpi）的空白纸。"""
    from .effects import apply_paper_texture, apply_vignette

    img = Image.new("RGB", (max(16, width), max(16, height)), color)
    rng = random.Random(seed)
    img = apply_paper_texture(img, 0.018, rng)
    img = apply_vignette(img, 0.045, rng)
    return img
