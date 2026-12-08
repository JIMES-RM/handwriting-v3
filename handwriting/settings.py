# -*- coding: utf-8 -*-
"""排版参数模型。键名与 v2 的 Parameter/*.json 兼容，可直接读取旧配置。"""
from __future__ import annotations

import copy
import json
import os
from dataclasses import dataclass, field, fields
from typing import List, Optional, Tuple

INK_PRESETS = {
    "黑色（中性笔）": "#0e1014",
    "蓝黑（钢笔）": "#1b2a4a",
    "纯蓝（圆珠笔）": "#15336b",
    "深灰（铅笔）": "#2f2f33",
    "墨绿（少见）": "#1d3328",
}

NO_LINE_START = "，。、；：？！）】》」』”’,.;:?!)]}>%‰…—～·"
NO_LINE_END = "（【《「『“‘([{<"


@dataclass
class Settings:
    # 版面（单位：背景图像素）
    font_size: float = 100.0
    line_spacing: float = 143.0
    left_margin: float = 180.0
    top_margin: float = 140.0
    right_margin: float = 100.0
    bottom_margin: float = 70.0
    word_spacing: float = 5.0
    glyph_squeeze: float = 0.76          # 字形横向比例（1=字体原样，0.6~0.7 接近常见的瘦长手写）
    slant_base: float = 0.04             # 整体右倾剪切系数（≈9°）
    line_wave: float = 0.05              # 行内基线波浪幅度（占字号）

    # 抖动
    line_spacing_sigma: float = 0.0
    font_size_sigma: float = 3.0
    word_spacing_sigma: float = 2.0
    perturb_x_sigma: float = 2.0
    perturb_y_sigma: float = 2.0
    perturb_theta_sigma: float = 0.032     # 弧度

    # 字体池
    font_paths: List[str] = field(default_factory=list)
    switch_min: int = 0
    switch_max: int = 20
    font_scale_jitter: float = 0.035
    slant_jitter: float = 0.02
    char_rot_sigma: float = 0.012        # 单字旋转（弧度）
    stroke_width_jitter: float = 0.16    # 单笔粗细抖动（笔压）
    stroke_dark_jitter: float = 0.12     # 单笔浓淡抖动
    connect_prob: float = 0.5
    connect_alpha: float = 0.45
    connect_width: float = 0.0105

    # 瑕疵
    error_every: int = 100
    wrong_ratio: float = 0.6
    extra_blots_per_page: int = 1
    strike_twice_ratio: float = 0.5
    bleed_prob: float = 0.02
    dry_prob: float = 0.012

    # 版面自然度
    indent_chars: float = 2.0
    line_drift: float = 1.1
    line_slope_sigma: float = 0.8

    # 成像
    pen_mm: float = 0.5                   # 笔迹粗细（毫米）
    ink_color: str = "#0e1014"
    ink_alpha: float = 1.0
    ink_gain: float = 1.8                # 落笔力度：>1 墨迹更黑更实（gamma 压缩）
    paper_noise: float = 0.0
    vignette: float = 0.0
    scan_tilt: float = 0.0

    seed: Optional[int] = None

    def copy(self) -> "Settings":
        return copy.deepcopy(self)

    def px_per_mm(self, page_width: float) -> float:
        return max(1.0, page_width) / 210.0

    def pen_px(self, page_width: float) -> float:
        return max(1.0, self.pen_mm * self.px_per_mm(page_width))

    def scaled(self, factor: float) -> "Settings":
        """按比例缩放像素类参数，用于低分辨率预览。"""
        s = self.copy()
        for name in (
            "font_size", "line_spacing", "left_margin", "top_margin",
            "right_margin", "bottom_margin", "word_spacing",
            "line_spacing_sigma", "font_size_sigma", "word_spacing_sigma",
            "perturb_x_sigma", "perturb_y_sigma", "line_drift",
            "line_slope_sigma",
        ):
            setattr(s, name, getattr(s, name) * factor)
        s.font_size = max(6.0, s.font_size)
        s.line_spacing = max(s.font_size * 1.02, s.line_spacing)
        return s

    def to_dict(self) -> dict:
        return {f.name: getattr(self, f.name) for f in fields(self)}

    def to_json(self, path: str) -> None:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", encoding="utf-8") as fp:
            json.dump(self.to_dict(), fp, ensure_ascii=False, indent=2)

    @classmethod
    def from_dict(cls, data: dict) -> "Settings":
        allowed = {f.name for f in fields(cls)}
        clean = {}
        for k, v in (data or {}).items():
            if k not in allowed:
                continue
            if k == "font_paths":
                clean[k] = [str(x) for x in (v or [])]
            elif k in ("switch_min", "switch_max", "error_every",
                       "extra_blots_per_page", "seed"):
                try:
                    clean[k] = int(v)
                except (TypeError, ValueError):
                    pass
            else:
                try:
                    clean[k] = float(v)
                except (TypeError, ValueError):
                    clean[k] = v
        return cls(**clean)

    @classmethod
    def from_json(cls, path: str) -> "Settings":
        with open(path, "r", encoding="utf-8") as fp:
            return cls.from_dict(json.load(fp))


MARGIN_RATIO = {"left": 0.060, "right": 0.035, "top": 0.045, "bottom": 0.030}


def autofit(
    image_size: Tuple[int, int],
    base: Settings,
    chars_per_line: int = 28,
    min_lines: int = 16,
    ruled: Optional[dict] = None,
) -> Settings:
    """按底图尺寸推算字号、行距、边距；有印刷横线时直接贴线。"""
    w, h = image_size
    s = base.copy()

    if ruled:
        spacing = float(ruled["spacing"])
        first = float(ruled["first"])
        s.font_size = max(10.0, min(spacing * 0.80, spacing * 0.95))
        s.line_spacing = spacing
        s.top_margin = max(0.0, first - s.font_size)
        s.left_margin = w * MARGIN_RATIO["left"]
        s.right_margin = w * MARGIN_RATIO["right"]
        s.bottom_margin = h * MARGIN_RATIO["bottom"]
        s.word_spacing = max(1.0, s.font_size * 0.04)
        s.line_drift = min(s.line_drift, s.font_size * 0.06)
        s.line_slope_sigma = min(s.line_slope_sigma, s.font_size * 0.07)
        return s

    left = w * MARGIN_RATIO["left"]
    right = w * MARGIN_RATIO["right"]
    top = h * MARGIN_RATIO["top"]
    bottom = h * MARGIN_RATIO["bottom"]

    usable_w = max(1.0, w - left - right)
    usable_h = max(1.0, h - top - bottom)

    sq = max(0.45, min(1.2, s.glyph_squeeze))
    fit_font = usable_w / max(1, chars_per_line) / (0.88 * sq)
    fit_font_h = usable_h / (max(1, min_lines) * 1.18)
    font_size = max(8.0, min(fit_font, fit_font_h))

    s.font_size = font_size
    s.line_spacing = font_size * 1.18
    s.left_margin = left
    s.right_margin = right
    s.top_margin = top
    s.bottom_margin = bottom
    s.word_spacing = max(1.0, font_size * 0.05)
    return s
