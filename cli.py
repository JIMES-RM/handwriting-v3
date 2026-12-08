# -*- coding: utf-8 -*-
"""命令行批量渲染（不想开界面时用）。

    python cli.py -t 稿子.txt -b Background/背景1.jpg -o Output -c 25 --pen 0.5

    # 不指定底图就用程序生成的空白 A4
    python cli.py -t 稿子.txt -f Fonts/我的字体.ttf -f Fonts/另一种.ttf
"""
from __future__ import annotations

import argparse
import os
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from handwriting import A4_SIZE, Settings, autofit, detect_rules, load_background, make_blank_paper, render


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="把手写稿渲染成图片")
    ap.add_argument("-t", "--text", required=True, help="稿件文件（.txt/.docx）或直接给一段文字")
    ap.add_argument("-b", "--background", help="底图路径；不填则用空白 A4")
    ap.add_argument("-o", "--out", default="Output", help="输出目录")
    ap.add_argument("-f", "--font", action="append", default=[], help="字体路径，可重复给多个")
    ap.add_argument("-c", "--chars", type=int, default=25, help="每行字数（只对空白纸生效）")
    ap.add_argument("--pen", type=float, default=0.5, help="笔迹粗细，单位 mm")
    ap.add_argument("--seed", type=int, default=None, help="随机种子，同种子结果可复现")
    ap.add_argument("--pages", type=int, default=0, help="最多输出几页，0=全部")
    ap.add_argument("--error-every", type=int, default=100, help="每多少字一处瑕疵，0=关闭")
    args = ap.parse_args(argv)

    # 稿件
    src = args.text
    if os.path.exists(src):
        ext = os.path.splitext(src)[1].lower()
        if ext == ".txt":
            for enc in ("utf-8", "gbk", "utf-16"):
                try:
                    text = open(src, encoding=enc).read()
                    break
                except UnicodeDecodeError:
                    continue
            else:
                print("无法识别文本编码", file=sys.stderr)
                return 2
        elif ext in (".docx", ".doc"):
            import docx
            doc = docx.Document(src)
            text = "\n".join(p.text for p in doc.paragraphs if p.text.strip())
        else:
            print("只支持 txt / docx", file=sys.stderr)
            return 2
        stem = os.path.splitext(os.path.basename(src))[0]
    else:
        text, stem = src, "手写稿"

    # 底图
    if args.background:
        bg = load_background(args.background)
        rules = detect_rules(bg)
        base = Settings.from_json(
            os.path.join(BASE_DIR, "Parameter", os.path.splitext(os.path.basename(args.background))[0] + ".json")
        ) if os.path.exists(os.path.join(BASE_DIR, "Parameter",
                                         os.path.splitext(os.path.basename(args.background))[0] + ".json")) else Settings()
    else:
        bg, rules, base = make_blank_paper(*A4_SIZE), None, Settings()

    # 字体
    fonts = args.font
    if not fonts:
        fdir = os.path.join(BASE_DIR, "Fonts")
        fonts = [os.path.join(fdir, f) for f in sorted(os.listdir(fdir))
                 if f.lower().endswith((".ttf", ".otf"))][:3] if os.path.isdir(fdir) else []
    if not fonts:
        print("没有可用字体，请用 -f 指定 .ttf", file=sys.stderr)
        return 2

    st = autofit(bg.size, base, chars_per_line=args.chars, ruled=rules)
    st.font_paths = fonts
    st.pen_mm = args.pen
    st.error_every = args.error_every
    st.seed = args.seed

    t0 = time.time()
    res = render(text, st, bg, max_pages=args.pages or None,
                 progress=lambda d, t, p: print(f"\r  第 {p + 1} 页 {d}/{t}", end="", flush=True))
    print()

    out_dir = os.path.join(args.out, stem)
    os.makedirs(out_dir, exist_ok=True)
    for i, page in enumerate(res.pages):
        path = os.path.join(out_dir, f"{stem}_{i + 1}.png")
        page.save(path)
        print(f"  {path}  {page.width}×{page.height}")

    n = res.stats
    print(f"完成：{len(res.pages)} 页 / {n['chars']} 字 / 涂改 {n['corrections']} 处 / "
          f"墨点 {n['blots']} 个 / 用时 {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
