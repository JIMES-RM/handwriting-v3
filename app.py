# -*- coding: utf-8 -*-
"""手写模拟器 v3 图形界面。"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from tkinter import colorchooser, filedialog, messagebox, ttk

try:
    from PIL import Image, ImageTk
except Exception as _exc:  # 依赖没装时给个能看懂的提示，而不是一闪而过的控制台报错
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk()
    _r.withdraw()
    _mb.showerror(
        "缺少依赖",
        f"{_exc}\n\n请先安装依赖：\n\"{sys.executable}\" -m pip install pillow numpy fonttools python-docx",
    )
    raise SystemExit(1)

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

try:
    from handwriting import (A4_SIZE, INK_PRESETS, Settings, autofit, detect_rules,
                             load_background, make_blank_paper, render)
except Exception as _exc:
    import tkinter as _tk
    from tkinter import messagebox as _mb
    _r = _tk.Tk()
    _r.withdraw()
    _mb.showerror(
        "缺少依赖",
        f"{_exc}\n\n请先安装依赖：\n\"{sys.executable}\" -m pip install pillow numpy fonttools python-docx",
    )
    raise SystemExit(1)
from handwriting.settings import Settings as _S  # noqa: F401

FONT_DIR = os.path.join(BASE_DIR, "Fonts")
BG_DIR = os.path.join(BASE_DIR, "Background")
PARAM_DIR = os.path.join(BASE_DIR, "Parameter")
USER_PARAM_DIR = os.path.join(PARAM_DIR, "Users")
DEFAULT_OUT = os.path.join(BASE_DIR, "Output")

PREVIEW_W, PREVIEW_H = 780, 880
BLANK_NAME = "空白 A4 纸（纯白 300dpi）"
A4_FILE = "A4空白纸"

SAMPLE_TEXT = """一、需求的基础与过程

这一部分主要是对软件需求有一个大致的了解，例如需求的概念，不同群体的人对需求有不同的理解。IEEE 对需求的定义是：用户为了解决问题或达到某些目标所需要的条件或能力；系统或系统部件为了满足合同、标准、规范或其他正式文档所规定的要求而需要具备的条件或能力。

软件系统通过影响问题域，能够帮助人们解决问题，称为解系统。解系统是问题的解决手段，但并不是问题的产生地。所以，解系统并不是问题域的一个部分，它们之间存在可以互相影响的接口，以实现交互活动。

功能需求被分为：业务需求、用户需求、系统需求。三者之间有所区别，将用户需求转化为系统需求是一个复杂的过程。"""

# 字段范围与提示
SPEC_BASIC = [
    ("font_size", "字号", 8, 400, "每个字的高度（像素）"),
    ("line_spacing", "行距", 10, 700, "两行之间的垂直距离"),
    ("word_spacing", "字距", -20, 60, "字与字之间的空隙，负数会更挤"),
    ("left_margin", "左边距", 0, 2000, ""),
    ("right_margin", "右边距", 0, 2000, ""),
    ("top_margin", "上边距", 0, 2000, ""),
    ("bottom_margin", "下边距", 0, 2000, ""),
    ("indent_chars", "段首缩进(字)", 0, 8, "每段第一行空几格"),
    ("glyph_squeeze", "字形窄度", 0.5, 1.2, "1=字体原样；0.72 接近瘦长的手写字"),
    ("slant_base", "右倾系数", -0.2, 0.4, "0.06 约 3.5 度，0.16 约 9 度"),
    ("line_drift", "行基线漂移", 0, 20, "每行上下随机漂移的幅度"),
    ("line_slope_sigma", "整行倾斜", 0, 20, "一行从左到右的倾斜量"),
]

SPEC_JITTER = [
    ("font_size_sigma", "字号抖动", 0, 20, "每个字大小的随机变化"),
    ("word_spacing_sigma", "字距抖动", 0, 20, ""),
    ("perturb_x_sigma", "笔画横移", 0, 20, "每一笔左右随机偏移"),
    ("perturb_y_sigma", "笔画纵移", 0, 20, "每一笔上下随机偏移"),
    ("perturb_theta_sigma", "笔画旋转", 0, 0.6, "每一笔的旋转角（弧度，0.05≈2.9°）"),
    ("line_spacing_sigma", "行距抖动", 0, 40, ""),
    ("line_wave", "行波浪", 0, 0.2, "一行中间的轻微起伏"),
    ("char_rot_sigma", "单字旋转", 0, 0.08, "每个字的整体歪斜"),
    ("stroke_width_jitter", "笔压粗细", 0, 0.5, "同一字里每笔的粗细差异"),
    ("stroke_dark_jitter", "笔压浓淡", 0, 0.5, "同一字里每笔的浓淡差异"),
]

SPEC_REAL = [
    ("pen_mm", "笔迹粗细(mm)", 0.2, 2.0, "0.5 约等于常用的中性笔"),
    ("ink_gain", "落笔力度", 0.6, 2.5, "越大墨越黑越实；1=原样"),
    ("error_every", "每多少字一次瑕疵", 0, 5000, "写错字或滴墨，0=关闭"),
    ("wrong_ratio", "其中写错字比例", 0, 1, "其余为墨水污点"),
    ("extra_blots_per_page", "每页额外墨点", 0, 10, ""),
    ("connect_prob", "牵丝连笔概率", 0, 1, "相邻两字之间带出细丝的概率"),
    ("connect_alpha", "牵丝浓淡", 0, 1, ""),
    ("bleed_prob", "洇墨概率", 0, 0.5, "笔画边缘发虚"),
    ("dry_prob", "断墨概率", 0, 0.5, "笔画出现飞白"),
    ("paper_noise", "纸张颗粒", 0, 0.2, "整体照片质感"),
    ("vignette", "四角压暗", 0, 0.5, ""),
    ("scan_tilt", "整体倾斜(度)", -5, 5, "整张纸轻微歪一点，像手机拍的"),
]


def _num(text: str, default: float) -> float:
    text = str(text).strip()
    if not text:
        return default
    return float(text)


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.settings = Settings()
        self.text = ""
        self.bg_path: str = ""
        self.bg_image: Image.Image | None = None
        self.rules: dict | None = None
        self.output_dir = DEFAULT_OUT
        self._busy = False
        self._photo = None
        self._font_paths: list[str] = []
        self._preview_after = None
        self.vars: dict[str, tk.StringVar] = {}
        # 后台线程不能直接操作 Tk，统一丢队列由主线程取出
        self._q: "queue.Queue" = queue.Queue()

        self._build_menu()
        self._build_ui()
        self._scan_fonts()
        self._scan_backgrounds()
        self._apply_settings(self.settings)
        self._set_text(SAMPLE_TEXT)
        self._pick_background(BLANK_NAME)
        self.root.after(40, self._pump)
        self.root.after(300, self._first_preview)

    def post(self, fn) -> None:

        self._q.put(fn)

    def _pump(self) -> None:
        try:
            while True:
                fn = self._q.get_nowait()
                try:
                    fn()
                except Exception as e:  # 单个回调出错不能把泵打断
                    print("callback error:", e)
        except queue.Empty:
            pass
        self.root.after(40, self._pump)

    # 界面骨架
    def _build_menu(self):
        bar = tk.Menu(self.root)
        m_file = tk.Menu(bar, tearoff=0)
        m_file.add_command(label="保存参数…", command=self.save_parameter)
        m_file.add_command(label="载入参数…", command=self.load_parameter)
        m_file.add_separator()
        m_file.add_command(label="打开输出目录", command=self.open_output)
        m_file.add_command(label="退出", command=self.root.destroy)
        bar.add_cascade(label="文件", menu=m_file)

        m_help = tk.Menu(bar, tearoff=0)
        m_help.add_command(label="使用说明", command=self.show_help)
        m_help.add_command(label="关于", command=self.show_about)
        bar.add_cascade(label="帮助", menu=m_help)
        self.root.config(menu=bar)

    def _build_ui(self):
        self.root.title("手写模拟器 v3.0  ·  逐字换体 · 牵丝连笔 · 错字涂改")
        self.root.geometry("1400x940")
        self.root.minsize(1260, 860)

        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass
        style.configure("Hint.TLabel", foreground="#666666")

        outer = ttk.Frame(self.root, padding=10)
        outer.pack(fill="both", expand=True)

        left = ttk.Frame(outer, width=480)
        left.pack(side="left", fill="both", expand=False)
        left.pack_propagate(False)

        right = ttk.Frame(outer)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))

        self.nb = ttk.Notebook(left)
        self.nb.pack(fill="both", expand=True)
        self._tab_text()
        self._tab_background()
        self._tab_font()
        self._tab_realism()
        self._tab_layout()

        bottom = ttk.Frame(left)
        bottom.pack(fill="x", pady=(8, 0))
        self.btn_preview = ttk.Button(bottom, text="预览", command=self.do_preview)
        self.btn_preview.pack(side="left")
        self.btn_export = ttk.Button(bottom, text="导出 PNG", command=self.do_export)
        self.btn_export.pack(side="left", padx=6)
        ttk.Button(bottom, text="输出目录…", command=self.choose_output).pack(side="left")

        topbar = ttk.Frame(right)
        topbar.pack(fill="x")
        ttk.Label(topbar, text="预览", font=("Microsoft YaHei UI", 11, "bold")).pack(side="left")
        self.lbl_info = ttk.Label(topbar, text="", style="Hint.TLabel")
        self.lbl_info.pack(side="left", padx=10)

        self.preview_box = tk.Label(right, bg="#d9d9d9", bd=0)
        self.preview_box.pack(fill="both", expand=True, pady=(6, 6))
        self._pv_size = (PREVIEW_W, PREVIEW_H)
        self.preview_box.bind("<Configure>", self._on_pv_resize)

        bar = ttk.Frame(right)
        bar.pack(fill="x")
        self.progress = ttk.Progressbar(bar, mode="determinate", maximum=100)
        self.progress.pack(side="left", fill="x", expand=True)
        self.lbl_status = ttk.Label(bar, text="就绪", width=34, anchor="e")
        self.lbl_status.pack(side="left", padx=(8, 0))

    # 各个标签页
    def _tab_text(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="稿件")

        bar = ttk.Frame(f)
        bar.pack(fill="x")
        ttk.Button(bar, text="导入 Word / TXT", command=self.import_file).pack(side="left")
        ttk.Button(bar, text="粘贴示例", command=lambda: self._set_text(SAMPLE_TEXT)).pack(side="left", padx=6)
        ttk.Button(bar, text="清空", command=lambda: self._set_text("")).pack(side="left")
        self.lbl_count = ttk.Label(bar, text="", style="Hint.TLabel")
        self.lbl_count.pack(side="right")

        self.txt = tk.Text(f, wrap="char", font=("Microsoft YaHei UI", 10),
                           undo=True, relief="solid", bd=1)
        sb = ttk.Scrollbar(f, command=self.txt.yview)
        self.txt.configure(yscrollcommand=sb.set)
        self.txt.pack(side="left", fill="both", expand=True, pady=(6, 0))
        sb.pack(side="left", fill="y", pady=(6, 0))
        self.txt.bind("<KeyRelease>", self._on_text_change)


    def _tab_background(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="背景")

        ttk.Label(f, text="纸张底图").grid(row=0, column=0, sticky="w")
        self.bg_var = tk.StringVar()
        self.bg_combo = ttk.Combobox(f, textvariable=self.bg_var, state="readonly", width=24)
        self.bg_combo.grid(row=0, column=1, columnspan=2, sticky="we", pady=4)
        self.bg_combo.bind("<<ComboboxSelected>>", self._on_bg_selected)

        ttk.Button(f, text="选择自定义图片…", command=self.choose_custom_bg) \
            .grid(row=1, column=1, columnspan=2, sticky="we", pady=(2, 8))

        self.lbl_bg = ttk.Label(f, text="", style="Hint.TLabel", wraplength=400, justify="left")
        self.lbl_bg.grid(row=2, column=0, columnspan=3, sticky="w", pady=(0, 8))

        self.auto_fit = tk.BooleanVar(value=True)
        ttk.Checkbutton(f, text="根据图片自动适配字号 / 行距 / 边距",
                        variable=self.auto_fit).grid(row=3, column=0, columnspan=3, sticky="w")

        ttk.Label(f, text="每行字数参考").grid(row=4, column=0, sticky="w", pady=(8, 0))
        self.cpl_var = tk.StringVar(value="42")
        ttk.Spinbox(f, from_=6, to=80, textvariable=self.cpl_var, width=6) \
            .grid(row=4, column=1, sticky="w", pady=(8, 0))
        ttk.Label(f, text="（没有横线时使用）", style="Hint.TLabel") \
            .grid(row=4, column=2, sticky="w", pady=(8, 0))

        ttk.Button(f, text="重新适配", command=self.apply_autofit) \
            .grid(row=5, column=1, columnspan=2, sticky="we", pady=(10, 0))
        ttk.Button(f, text="打开 Background 文件夹", command=lambda: self._open_dir(BG_DIR)) \
            .grid(row=6, column=1, columnspan=2, sticky="we", pady=(6, 0))
        f.columnconfigure(2, weight=1)

    def _tab_font(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="字体")

        ttk.Label(f, text="参与随机切换的字体（可多选，Ctrl 点击）").pack(anchor="w")
        box = ttk.Frame(f)
        box.pack(fill="both", expand=True, pady=4)
        self.font_list = tk.Listbox(box, selectmode="extended", exportselection=False,
                                    font=("Microsoft YaHei UI", 9), height=7,
                                    relief="solid", bd=1)
        sb = ttk.Scrollbar(box, command=self.font_list.yview)
        self.font_list.configure(yscrollcommand=sb.set)
        self.font_list.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(2, 8))
        ttk.Button(bar, text="全选", command=self.select_all_fonts).pack(side="left")
        ttk.Button(bar, text="只选新字体", command=self.select_new_fonts).pack(side="left", padx=6)
        ttk.Button(bar, text="打开 Fonts 文件夹", command=lambda: self._open_dir(FONT_DIR)).pack(side="left")

        grid = ttk.Frame(f)
        grid.pack(fill="x")
        ttk.Label(grid, text="换字体间隔").grid(row=0, column=0, sticky="w")
        self.sw_min = tk.StringVar(value="0")
        self.sw_max = tk.StringVar(value="20")
        ttk.Spinbox(grid, from_=0, to=200, textvariable=self.sw_min, width=5) \
            .grid(row=0, column=1, padx=(6, 2))
        ttk.Label(grid, text="~").grid(row=0, column=2)
        ttk.Spinbox(grid, from_=0, to=200, textvariable=self.sw_max, width=5) \
            .grid(row=0, column=3, padx=(2, 6))
        ttk.Label(grid, text="字", style="Hint.TLabel").grid(row=0, column=4, sticky="w")

        ttk.Label(f, style="Hint.TLabel", wraplength=420, justify="left",
                  text="写完这么多字就换一种字体，间隔在两者之间随机取。\n"
                       "字体缺字时会自动换用池里其他字体，不会出现方框。").pack(anchor="w", pady=(8, 0))

    def _tab_realism(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="真实感")
        self._spec_grid(f, SPEC_REAL, columns=2)
        ink_row = (len(SPEC_REAL) + 1) // 2 + 1
        ttk.Label(f, text="墨色").grid(row=ink_row, column=0, sticky="w", pady=(8, 0))
        self.ink_var = tk.StringVar(value=list(INK_PRESETS)[0])
        cb = ttk.Combobox(f, textvariable=self.ink_var, state="readonly",
                          values=list(INK_PRESETS) + ["自定义…"], width=16)
        cb.grid(row=ink_row, column=1, columnspan=3, sticky="we", pady=(8, 0))
        cb.bind("<<ComboboxSelected>>", self._on_ink_change)
        self._ink_custom = list(INK_PRESETS.values())[0]

    def _tab_layout(self):
        f = ttk.Frame(self.nb, padding=8)
        self.nb.add(f, text="版面")
        ttk.Label(f, text="版面（像素）", font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=0, column=0, columnspan=4, sticky="w")
        self._spec_grid(f, SPEC_BASIC, columns=2, row0=1)

        base = 1 + (len(SPEC_BASIC) + 1) // 2
        ttk.Separator(f, orient="horizontal").grid(row=base, column=0, columnspan=4,
                                                   sticky="we", pady=8)
        ttk.Label(f, text="手写痕迹", font=("Microsoft YaHei UI", 9, "bold")).grid(
            row=base + 1, column=0, columnspan=4, sticky="w")
        self._spec_grid(f, SPEC_JITTER, columns=2, row0=base + 2)
        ttk.Button(f, text="恢复默认排版", command=self.reset_layout) \
            .grid(row=base + 2 + (len(SPEC_JITTER) + 1) // 2, column=0,
                  columnspan=2, sticky="w", pady=(8, 0))

    def _spec_grid(self, parent, spec, columns=2, row0=0):
        rows = (len(spec) + columns - 1) // columns
        for i, (name, label, lo, hi, tip) in enumerate(spec):
            r = row0 + i % rows
            c = (i // rows) * 2
            var = self.vars.get(name)
            if var is None:
                var = tk.StringVar()
                self.vars[name] = var
            ttk.Label(parent, text=label).grid(row=r, column=c, sticky="w", pady=1)
            ent = ttk.Entry(parent, textvariable=var, width=8)
            ent.grid(row=r, column=c + 1, sticky="w", padx=(4, 12), pady=1)
            if tip:
                self._tip(ent, tip)

    def _tip(self, widget, text):
        tip = {"win": None}

        def enter(_):
            x = widget.winfo_rootx() + 12
            y = widget.winfo_rooty() + widget.winfo_height() + 4
            win = tk.Toplevel(widget)
            win.wm_overrideredirect(True)
            win.wm_geometry(f"+{x}+{y}")
            tk.Label(win, text=text, bg="#ffffe1", relief="solid", bd=1,
                     font=("Microsoft YaHei UI", 8)).pack()
            tip["win"] = win

        def leave(_):
            if tip["win"]:
                tip["win"].destroy()
                tip["win"] = None

        widget.bind("<Enter>", enter)
        widget.bind("<Leave>", leave)

    # 数据装载
    def _scan_fonts(self):
        self._font_paths = []
        self.font_list.delete(0, "end")
        if not os.path.isdir(FONT_DIR):
            return
        for f in sorted(os.listdir(FONT_DIR)):
            if f.lower().endswith((".ttf", ".otf")):
                self._font_paths.append(os.path.join(FONT_DIR, f))
                self.font_list.insert("end", os.path.splitext(f)[0])
        self.select_new_fonts()

    def select_all_fonts(self):
        if self.font_list.size():
            self.font_list.select_set(0, "end")

    def select_new_fonts(self):

        self.font_list.selection_clear(0, "end")
        names = self.font_list.get(0, "end")
        picked = [i for i, n in enumerate(names) if "小豆" in n or "XiaoDou" in n]
        if not picked:
            picked = list(range(min(3, len(names))))
        for i in picked:
            self.font_list.selection_set(i)

    def _scan_backgrounds(self):
        self._bg_names = []
        if os.path.isdir(BG_DIR):
            for f in sorted(os.listdir(BG_DIR)):
                if f.lower().endswith((".jpg", ".jpeg", ".png", ".bmp", ".webp")):
                    stem = os.path.splitext(f)[0]
                    if stem == A4_FILE:
                        continue
                    self._bg_names.append(stem)
        self.bg_combo["values"] = [BLANK_NAME] + self._bg_names + ["＋ 选择自定义图片…"]

    def _set_text(self, text: str):
        self.text = text
        self.txt.delete("1.0", "end")
        self.txt.insert("1.0", text)
        self._update_count()

    def _on_text_change(self, _event=None):
        self.text = self.txt.get("1.0", "end-1c")
        self._update_count()

    def _update_count(self):
        n = sum(1 for c in self.text if not c.isspace())
        self.lbl_count.configure(text=f"共 {n} 字")

    # 背景
    def _on_bg_selected(self, _event=None):
        name = self.bg_var.get()
        if name.startswith("＋"):
            self.choose_custom_bg()
            return
        self._pick_background(name)

    def _pick_background(self, name: str | None):
        if not name:
            return
        if name == BLANK_NAME:
            self.bg_var.set(name)
            a4_path = None
            for ext in (".png", ".jpg", ".jpeg", ".bmp"):
                p = os.path.join(BG_DIR, A4_FILE + ext)
                if os.path.exists(p):
                    a4_path = p
                    break
            if a4_path:
                self.bg_path = a4_path
                self.bg_image = load_background(a4_path, upscale_below=0, downscale_above=10**9)
                src = "Background/" + os.path.basename(a4_path)
            else:
                self.bg_path = ""
                self.bg_image = make_blank_paper(*A4_SIZE)
                src = "内置生成（未找到 Background/A4空白纸.png）"
            self.rules = None
            w, h = self.bg_image.size
            self.lbl_bg.configure(
                text=f"空白 A4 纸　{w}×{h}px（300dpi）　{src}\n纯白底，按留白比例自动排布")
            self.apply_autofit(silent=True)
            return
        path = None
        for ext in (".jpg", ".jpeg", ".png", ".bmp", ".webp"):
            p = os.path.join(BG_DIR, name + ext)
            if os.path.exists(p):
                path = p
                break
        if not path:
            return
        self.bg_path = path
        self.bg_var.set(name)
        try:
            self.bg_image = load_background(path)
        except Exception as e:
            messagebox.showerror("背景读取失败", str(e))
            return
        try:
            self.rules = detect_rules(self.bg_image)
        except Exception:
            self.rules = None
        w, h = self.bg_image.size
        if self.rules:
            info = (f"尺寸 {w}×{h}px　检测到印刷横线：行距 {self.rules['spacing']:.0f}px，"
                    f"首条线 y={self.rules['first']:.0f}")
        else:
            info = f"尺寸 {w}×{h}px　未检测到横线，将按留白比例排布"
        self.lbl_bg.configure(text=info)
        self.apply_autofit(silent=True)

    def choose_custom_bg(self):
        path = filedialog.askopenfilename(
            title="选择背景图片",
            filetypes=[("图片", "*.jpg *.jpeg *.png *.bmp *.webp"), ("全部", "*.*")])
        if not path:
            return
        self.bg_path = path
        try:
            self.bg_image = load_background(path)
        except Exception as e:
            messagebox.showerror("背景读取失败", str(e))
            return
        try:
            self.rules = detect_rules(self.bg_image)
        except Exception:
            self.rules = None
        name = os.path.splitext(os.path.basename(path))[0]
        self.bg_var.set(name)
        w, h = self.bg_image.size
        if self.rules:
            info = (f"自定义：{name}　{w}×{h}px\n检测到横线：行距 {self.rules['spacing']:.0f}px，"
                    f"首条线 y={self.rules['first']:.0f}（文字会贴着印刷线写）")
        else:
            info = f"自定义：{name}　{w}×{h}px\n未检测到横线，按 A4 留白比例自动排布"
        self.lbl_bg.configure(text=info)
        self.apply_autofit(silent=True)

    def apply_autofit(self, silent=False):
        if self.bg_image is None:
            return
        base = self._read_settings(quiet=True)
        chars = 42
        try:
            chars = max(6, int(float(self.cpl_var.get())))
        except Exception:
            pass
        st = autofit(self.bg_image.size, base, chars_per_line=chars, ruled=self.rules)
        st.font_paths = base.font_paths
        self._apply_settings(st, keep_font=False)
        if not silent:
            self.set_status("已按图片重新适配")

    # 设置读写
    def _read_settings(self, quiet=False) -> Settings:
        st = self.settings.copy()
        for name, var in self.vars.items():
            try:
                val = _num(var.get(), getattr(st, name))
            except ValueError:
                if not quiet:
                    messagebox.showwarning("参数错误", f"「{name}」不是有效数字")
                val = getattr(st, name)
            setattr(st, name, val)
        sel = self.font_list.curselection()
        st.font_paths = [self._font_paths[i] for i in sel]
        try:
            st.switch_min = int(float(self.sw_min.get()))
            st.switch_max = int(float(self.sw_max.get()))
        except ValueError:
            st.switch_min, st.switch_max = 0, 20
        name = self.ink_var.get()
        st.ink_color = INK_PRESETS.get(name, self._ink_custom)
        st.font_size = max(6.0, st.font_size)
        st.line_spacing = max(st.font_size * 1.0, st.line_spacing)
        self.settings = st
        return st

    def _apply_settings(self, st: Settings, keep_font: bool = True):
        for name, var in self.vars.items():
            val = getattr(st, name, None)
            if val is None:
                continue
            if isinstance(val, float) and val.is_integer():
                val = int(val)
            var.set(str(val))
        if keep_font:
            self.sw_min.set(str(st.switch_min))
            self.sw_max.set(str(st.switch_max))
            for k, v in INK_PRESETS.items():
                if v.lower() == str(st.ink_color).lower():
                    self.ink_var.set(k)
                    break
            else:
                self._ink_custom = st.ink_color
                self.ink_var.set("自定义…")
        self.settings = st

    def reset_layout(self):
        st = self.settings.copy()
        d = Settings()
        for name, *_ in SPEC_BASIC + SPEC_JITTER:
            setattr(st, name, getattr(d, name))
        if self.bg_image is not None:
            st = autofit(self.bg_image.size, st, ruled=self.rules)
        st.font_paths = self.settings.font_paths
        self._apply_settings(st, keep_font=False)

    def _on_ink_change(self, _event=None):
        name = self.ink_var.get()
        if name == "自定义…":
            rgb, hexv = colorchooser.askcolor(color=self._ink_custom, title="选择墨色")
            if hexv:
                self._ink_custom = hexv
            else:
                self.ink_var.set(list(INK_PRESETS)[0])

    # 预览 / 导出
    def do_preview(self):
        if self._busy:
            self.set_status("上一个任务还没跑完，请稍等…")
            return
        if self.bg_image is None:
            messagebox.showinfo("提示", "请先选择背景")
            return
        text = self.txt.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showinfo("提示", "稿件是空的")
            return
        st = self._read_settings()
        if not st.font_paths:
            messagebox.showinfo("提示", "请至少选择一种字体")
            return
        self._busy = True
        self.set_status("正在渲染预览…")
        self.progress["value"] = 0

        def work():
            try:
                w, h = self.bg_image.size
                factor = min(self._pv_size[0] / w, self._pv_size[1] / h, 1.0)
                # 参数与底图同步缩放，否则缩小后文字会成一团
                small = self.bg_image.resize(
                    (max(1, int(w * factor)), max(1, int(h * factor))), Image.LANCZOS)
                pst = st.scaled(factor)
                res = render(text, pst, small, max_pages=1)
                self.post(lambda: self._show_preview(res, factor))
            except Exception as e:
                err = e
                self.post(lambda: self._fail(err))

        threading.Thread(target=work, daemon=True).start()

    def _first_preview(self):
        if not self._font_paths:
            self.set_status("没有找到字体：把 .ttf 放进 Fonts/ 目录后重启")
            self.preview_box.configure(
                text="还没有可用字体\n\n把 .ttf 文件放进程序目录的 Fonts\\ 文件夹，\n"
                     "然后重新打开本程序。\n\n（字体需自备，仓库不含字体文件）",
                font=("Microsoft YaHei UI", 11), fg="#666666", justify="center")
            return
        self.do_preview()

    def _on_pv_resize(self, event):
        # 按面板实际大小渲染，避免图片被裁
        self._pv_size = (max(160, event.width - 6), max(160, event.height - 6))

    def _show_preview(self, res, factor):
        img = res.pages[0].convert("RGB")
        self._photo = ImageTk.PhotoImage(img)
        self.preview_box.configure(image=self._photo, width=img.width, height=img.height)
        self.lbl_info.configure(
            text=f"{img.width}×{img.height} 预览  ·  正文 {res.stats['chars']} 字"
                 f" ·  涂改 {res.stats['corrections']} 处 ·  墨点 {res.stats['blots']} 个")
        self._busy = False
        self.progress["value"] = 100
        self.set_status("预览完成")

    def _fail(self, err):
        self._busy = False
        self.progress["value"] = 0
        self.set_status("出错了")
        messagebox.showerror("渲染失败", str(err))

    def do_export(self):
        if self._busy:
            self.set_status("上一个任务还没跑完，请稍等…")
            return
        if self.bg_image is None:
            messagebox.showinfo("提示", "请先选择背景")
            return
        text = self.txt.get("1.0", "end-1c")
        if not text.strip():
            messagebox.showinfo("提示", "稿件是空的")
            return
        st = self._read_settings()
        if not st.font_paths:
            messagebox.showinfo("提示", "请至少选择一种字体")
            return
        if not os.path.isdir(self.output_dir):
            try:
                os.makedirs(self.output_dir, exist_ok=True)
            except Exception as e:
                messagebox.showerror("无法创建输出目录", str(e))
                return
        stem = self._source_stem or time.strftime("手写稿_%Y%m%d_%H%M%S")
        out_dir = os.path.join(self.output_dir, stem)
        i = 2
        base = out_dir
        while os.path.exists(out_dir):
            out_dir = f"{base}_{i}"
            i += 1
        os.makedirs(out_dir, exist_ok=True)

        self._busy = True
        self.progress["value"] = 0
        self.set_status("正在生成…")

        def work():
            try:
                def prog(done, total, page):
                    pct = min(99, int(done * 100 / max(1, total)))
                    self.post(lambda: self._set_progress(pct, page))

                res = render(text, st, self.bg_image, progress=prog)
                for i, page in enumerate(res.pages):
                    page.save(os.path.join(out_dir, f"{stem}_{i + 1}.png"))
                self.post(lambda: self._export_done(out_dir, res))
            except Exception as e:
                err = e
                self.post(lambda: self._fail(err))

        threading.Thread(target=work, daemon=True).start()

    def _set_progress(self, pct, page):
        self.progress["value"] = pct
        self.set_status(f"正在生成第 {page + 1} 页… {pct}%")

    def _export_done(self, out_dir, res):
        self._busy = False
        self.progress["value"] = 100
        n = len(res.pages)
        extra = ""
        if res.stats.get("fallback"):
            extra = f"，{res.stats['fallback']} 个字换用了备用字体"
        self.set_status(f"完成：{n} 页")
        if messagebox.askyesno("已完成",
                               f"共生成 {n} 页，保存在：\n{out_dir}\n\n"
                               f"涂改 {res.stats['corrections']} 处，墨点 {res.stats['blots']} 个{extra}\n\n"
                               "现在打开文件夹吗？"):
            self._open_dir(out_dir)

    # 杂项
    _source_stem = ""

    def import_file(self):
        path = filedialog.askopenfilename(
            title="选择稿件",
            filetypes=[("Word / 文本", "*.docx *.doc *.txt"), ("全部", "*.*")])
        if not path:
            return
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext == ".txt":
                for enc in ("utf-8", "gbk", "utf-16", "ansi"):
                    try:
                        with open(path, "r", encoding=enc) as fp:
                            text = fp.read()
                        break
                    except UnicodeDecodeError:
                        continue
                else:
                    raise RuntimeError("无法识别文本编码")
            elif ext in (".docx", ".doc"):
                import docx
                doc = docx.Document(path)
                parts = []
                for p in doc.paragraphs:
                    if p.text.strip():
                        parts.append(p.text)
                text = "\n".join(parts)
            else:
                raise RuntimeError("只支持 docx / doc / txt")
        except Exception as e:
            messagebox.showerror("读取失败", str(e))
            return
        self._source_stem = os.path.splitext(os.path.basename(path))[0]
        self._set_text(text)
        self.set_status(f"已导入 {os.path.basename(path)}")

    def choose_output(self):
        d = filedialog.askdirectory(title="选择输出目录", initialdir=self.output_dir)
        if d:
            self.output_dir = d
            self.set_status(f"输出到 {d}")

    def save_parameter(self):
        st = self._read_settings()
        os.makedirs(USER_PARAM_DIR, exist_ok=True)
        path = filedialog.asksaveasfilename(
            title="保存参数", defaultextension=".json", initialdir=USER_PARAM_DIR,
            filetypes=[("参数文件", "*.json")])
        if not path:
            return
        try:
            st.to_json(path)
            self.set_status("参数已保存")
        except Exception as e:
            messagebox.showerror("保存失败", str(e))

    def load_parameter(self):
        path = filedialog.askopenfilename(
            title="载入参数", initialdir=USER_PARAM_DIR,
            filetypes=[("参数文件", "*.json"), ("全部", "*.*")])
        if not path:
            return
        try:
            st = Settings.from_json(path)
        except Exception as e:
            messagebox.showerror("载入失败", str(e))
            return
        self._apply_settings(st)
        names = {os.path.basename(p): i for i, p in enumerate(self._font_paths)}
        self.font_list.selection_clear(0, "end")
        for p in st.font_paths:
            i = names.get(os.path.basename(p))
            if i is not None:
                self.font_list.selection_set(i)
        self.set_status("参数已载入")

    def open_output(self):
        self._open_dir(self.output_dir)

    def _open_dir(self, path):
        if not os.path.isdir(path):
            messagebox.showinfo("提示", f"目录还不存在：\n{path}")
            return
        try:
            os.startfile(path)  # type: ignore[attr-defined]
        except Exception:
            pass

    def set_status(self, text: str):
        self.lbl_status.configure(text=text)

    def show_help(self):
        messagebox.showinfo("使用说明", """1. 在「稿件」里粘贴或导入文字；
2. 「背景」里选一张纸，或点「选择自定义图片」——程序会尝试识别纸上的横线，把字写在线上面；
3. 「字体」里勾选要参与随机切换的字体，设置每隔多少字换一次；
4. 「真实感」里控制写错字、墨点、牵丝、颗粒等细节；
5. 点「预览」看效果，满意后「导出 PNG」。

提示：导出的是原始像素尺寸，一张 A4 纸约 3000×3300 像素，放大看仍然是笔迹。""")

    def show_about(self):
        messagebox.showinfo("关于", "手写模拟器 v3.0\n\n排版内核重写：笔画级抖动 · 逐字换体 · 牵丝连笔 · 错字涂改\n"
                                    "字体与背景沿用原版目录结构，可直接替换。")


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.15)
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
