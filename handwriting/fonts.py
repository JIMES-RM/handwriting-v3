# -*- coding: utf-8 -*-
"""字体池：加载、缺字检测、按段轮换。"""
from __future__ import annotations

import os
import random
import sys
from typing import Dict, Iterable, List, Optional, Sequence

from PIL import ImageFont

# 兜底字体（系统自带，保证生僻字不会变成豆腐块）
_SYSTEM_FALLBACKS = [
    r"C:\Windows\Fonts\simkai.ttf",     # 楷体
    r"C:\Windows\Fonts\simfang.ttf",    # 仿宋
    r"C:\Windows\Fonts\msyh.ttc",       # 微软雅黑
    r"C:\Windows\Fonts\simsun.ttc",     # 宋体
]

_WS = set(" \t\u3000\r")


class FontFace:


    __slots__ = ("path", "name", "_charset", "_fonts", "_fallback")

    def __init__(self, path: str):
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        self._charset: Optional[set] = None
        self._fonts: Dict[int, ImageFont.FreeTypeFont] = {}
        self._fallback = False


    def _load_charset(self) -> set:
        if self._charset is not None:
            return self._charset
        charset = set()
        try:
            from fontTools.ttLib import TTFont
            tf = TTFont(self.path, fontNumber=0, lazy=True)
            try:
                for table in tf["cmap"].tables:
                    charset |= set(table.cmap.keys())
            finally:
                tf.close()
        except Exception:
            # 读不到 cmap 时退化为全部支持
            charset = set()
            self._fallback = True
            if os.environ.get("HANDWRITING_DEBUG"):
                print(f"[fonts] 无法读取 cmap: {self.path}", file=sys.stderr)
        self._charset = charset
        return charset

    def has(self, ch: str) -> bool:
        if ch in _WS:
            return True
        if self._fallback:
            return True
        return ord(ch) in self._load_charset()


    def font(self, size: int) -> ImageFont.FreeTypeFont:
        size = max(1, int(size))
        f = self._fonts.get(size)
        if f is None:
            if len(self._fonts) > 64:
                self._fonts.clear()
            f = ImageFont.truetype(self.path, size)
            self._fonts[size] = f
        return f

    def __repr__(self) -> str:  # pragma: no cover
        return f"<FontFace {self.name}>"


class FontBook:

    def __init__(self, paths: Sequence[str]):
        self.faces: List[FontFace] = []
        self._by_path: Dict[str, FontFace] = {}
        for p in paths:
            if p and os.path.exists(p):
                self.faces.append(self._get_or_create(p))
        self._system: List[FontFace] = []
        for p in _SYSTEM_FALLBACKS:
            if os.path.exists(p):
                self._system.append(self._get_or_create(p))
        self._pick_cache: Dict[tuple, FontFace] = {}

    def _get_or_create(self, path: str) -> FontFace:
        path = os.path.abspath(path)
        face = self._by_path.get(path)
        if face is None:
            face = FontFace(path)
            self._by_path[path] = face
        return face


    def resolve(self, ch: str, prefer: Optional[FontFace] = None) -> Optional[FontFace]:
        """返回能写出该字的字体，找不到返回 None。"""
        key = (ch, prefer.path if prefer else "")
        hit = self._pick_cache.get(key)
        if hit is not None:
            return hit
        face = None
        if prefer is not None and prefer.has(ch):
            face = prefer
        else:
            for f in self.faces:
                if f.has(ch):
                    face = f
                    break
            else:
                for f in self._system:
                    if f.has(ch):
                        face = f
                        break
        if face is not None and len(self._pick_cache) < 20000:
            self._pick_cache[key] = face
        return face


    def segments(self, text: str, lo: int, hi: int, rng: random.Random) -> List[int]:
        """返回每个字的字体下标；段长在 [lo, hi] 内随机，相邻段不同字体。"""
        n = len(self.faces)
        if n == 0:
            return []
        if n == 1:
            return [0] * len(text)
        lo = max(1, int(lo))
        hi = max(lo, int(hi))
        out: List[int] = []
        last = -1
        while len(out) < len(text):
            idx = rng.randrange(n)
            if idx == last:
                idx = (idx + 1 + rng.randrange(n - 1)) % n
            last = idx
            run = rng.randint(lo, hi)
            out.extend([idx] * min(run, len(text) - len(out)))
        return out
