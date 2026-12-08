# 手写模拟器 v3 · Handwriting Simulator

[English](README.en.md)

把一段文字渲染成**看起来像人手写**的图片：逐字换字体、笔画级抖动、字间牵丝、写错字划掉、墨水污点，
并且能贴着你自己的纸（照片、扫描件、空白 A4）来排。

![界面](assets/ui.jpg)

![效果](assets/sample.jpg)



**不想装 Python？** 下载 [Release](https://github.com/JIMES-RM/handwriting-v3/releases/latest) 里的 Windows 免安装包（38 MB），解压双击 `手写模拟器v3.exe` 即可。

---

## 特性

| | 说明 |
|---|---|
| **逐字换字体** | 字体池里的字形按段随机切换（段长 0~20 字可调），换段时连字号偏置、倾斜、墨色浓淡一起换，像换了只手在写 |
| **缺字兜底** | 手写字体通常只收 4500 常用字，遇到生僻字自动换池里其他字体，再不行用系统楷体，不会出豆腐块 |
| **笔画级抖动** | 每个字拆成连通的笔画，逐笔旋转 + 位移——这是手写和印刷字体最本质的差别 |
| **牵丝连笔** | 相邻两字之间甩出一条细丝，两端细、中间淡，只在同一段字体且距离够近时出现 |
| **写错字涂改** | 每 N 字挑一处写形近字，再用略斜的一两道横线划掉，然后旁边重写 |
| **墨水污点** | 墨团由多个椭圆叠成，带飞溅小点；另有断墨（飞白）与洇墨（边缘发虚） |
| **纸张自适应** | 自动识别纸上的印刷横线（FFT 找周期 + 相位细调），把基线贴到线上；白纸则按 A4 留白比例反推字号行距 |
| **笔迹粗细** | 按毫米给，默认 0.5mm；用矢量描边加粗，不会糊边 |
| **长文分页** | 一张 A4 一个 PNG，自动续页 |

## 快速开始

需要 **Python 3.9+**，依赖只有四个：

```bash
pip install pillow numpy fonttools python-docx
```

**图形界面**：双击 `启动手写模拟器.bat`（Windows）。macOS / Linux 直接 `python app.py`。

**命令行**：

```bash
python cli.py -t 稿子.txt -o Output -c 25 --pen 0.5
python cli.py -t 稿子.txt -b Background/背景1.jpg --seed 42
```

```
-t  稿件（.txt / .docx，或直接给一段文字）
-b  底图路径（不给就用程序生成的空白 A4）
-f  字体路径，可重复；不给就取 Fonts/ 下前三个
-c  每行字数（只对空白纸生效）
--pen 笔迹粗细(mm)   --seed 随机种子   --pages 最多几页
```

## 目录

```
├─ app.py                界面（Tkinter）
├─ cli.py                命令行
├─ handwriting/
│  ├─ settings.py        参数模型 / 自动适配
│  ├─ fonts.py           字体池、缺字兜底、分段
│  ├─ glyph.py           单字渲染（笔画级抖动、加粗）
│  ├─ effects.py         墨点、划线、颗粒、暗角、牵丝
│  ├─ engine.py          排版主循环（分页、禁则、事件）
│  ├─ paper.py           底图载入、横线检测、空白 A4 生成
│  └─ confuse.py         形近字表
├─ Fonts/                字体放这里（见下方版权说明）
├─ Background/           纸张照片放这里
├─ Parameter/            参数 JSON（含原版模板）
└─ 使用说明.md            详细说明
```

## 参数速查

程序里所有长度单位都是**底图像素**。常用几个：

| 参数 | 含义 |
|---|---|
| `font_size` / `line_spacing` | 字号 / 行距 |
| `pen_mm` | 笔迹粗细（毫米），按「图宽 = A4 的 210mm」折算 |
| `switch_min` / `switch_max` | 每隔多少字换一种字体 |
| `error_every` | 每多少字出现一次瑕疵（0 = 关闭） |
| `wrong_ratio` | 瑕疵里「写错字」的比例，其余是墨点 |
| `connect_prob` | 相邻两字牵丝的概率 |
| `perturb_x/y/theta_sigma` | 笔画横移 / 纵移 / 旋转强度 |

完整列表见 `handwriting/settings.py`，参数可以存成 JSON 复用（`Parameter/Users/`）。

## 实现要点

1. **字形 → 笔画**：把字渲染成 alpha 蒙版，用「行程 + 并查集」做 4 连通域标记，
   避免逐像素 Python 循环；每个连通域单独旋转、位移，再取最大值合成回去。
2. **换行**：中文标点不能出现在行首，超出行尾时允许「悬挂」；
   段首缩进两格；字距按**墨迹宽度**推进（草书字形的长尾巴也能排得下）。
3. **横线检测**：行投影去趋势 → FFT 找主周期 → 在小邻域内细调周期与相位，
   最后用「线位置的暗度要明显高于全图」做校验，白纸不会误判。
4. **性能**：纸张颗粒、暗角用 PIL 的 `add` / `multiply` 在 C 层算（整页 0.1s），
   渲染约 4ms/字，一张 A4（600 字）3~4 秒。

## 字体与纸张的版权

**仓库里不含任何字体和纸张照片**：

- `Fonts/` 下的商业字体**不能**随代码分发，请自备有授权的 `.ttf`；
- `Background/` 的纸张照片请用自己拍的；

找到字体后直接丢进 `Fonts/`，重开程序即可在「字体」页勾选。
推荐一个字体网站：https://www.fonts.net.cn/fonts-zh/tag-shouxie2-1.html

## 相关

- 思路参考了 [handright](https://github.com/Gsllchb/Handright)（逐笔画扰动的经典实现），
  但本项目的排版、字体切换、涂改与墨点效果均为重写。
- 早期 v2.0 是个 PyInstaller 打包的单文件小工具，本版与它不共享代码。

## License

MIT，见 [LICENSE](LICENSE)。
