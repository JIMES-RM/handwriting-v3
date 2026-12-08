# -*- coding: utf-8 -*-
"""手写模拟引擎。"""
from .settings import Settings, INK_PRESETS, autofit
from .engine import render, RenderResult
from .fonts import FontBook, FontFace
from .paper import A4_SIZE, load_background, detect_rules, make_blank_paper

__all__ = [
    "Settings", "INK_PRESETS", "autofit",
    "render", "RenderResult",
    "FontBook", "FontFace",
    "load_background", "detect_rules", "make_blank_paper", "A4_SIZE",
]
