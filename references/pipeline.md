# Detailed Walkthrough, Commands and Failure Cases / 详细流程、命令与错误案例

## Environment / 环境依赖

```bash
python -m pip install -r requirements.txt   # 或 pip install pypdf
npm install                                  # 锁定 katex / markdown-it 版本
```

系统需有 poppler 工具：`pdftotext` / `pdftoppm` / `pdffonts` / `pdfimages` / `pdfinfo`。
装完跑 `python scripts/check_env.py` 自检，缺什么会直接列出来。

依赖装在技能根目录即可，跨任务复用；Node 从脚本位置向上查找 `node_modules`，不需要 `NODE_PATH`。仅当依赖装在别处时才设 `NODE_PATH=<dir>/node_modules`。每份 PDF 只建自己的渲染临时目录（例如 `./tmp135`），校验完删渲染图即可；依赖目录不要删。

## Deterministic CLI / 确定性 CLI

`scripts/pdfmath.py` 把"体检 + 建工作区 + 校验"收成子命令，不调用任何模型：

```bash
python scripts/pdfmath.py inspect file.pdf       # 路线/数学页/候选样张页，--json 给机器读
python scripts/pdfmath.py prepare file.pdf -o work/
python scripts/pdfmath.py crop file.pdf --page 3 --region x,y,w,h --dpi 400 -o work/
python scripts/pdfmath.py check out.md           # 静态 + KaTeX + 预览
```

- `prepare` 自动判定扫描件：文本层路线只渲染数学页（200 dpi），扫描件全页 300 dpi；`--mode` / `--pages` / `--all-pages` / `--dpi` 可覆盖。
- 幂等：源文件 sha256、mode、dpi 都没变时复用已有图片，`--force` 才重渲。部分页失败不中止，返回 4，并在 `manifest.json` 的 `failed_pages` 里列出。
- `manifest.json` 里的 `candidate_sample_page` 只是候选（数学字符数最多的一页），不阻断批量；`--sample-page` 覆盖；扫描件算不出密度就不硬选。
- `NEXT_STEPS.md` 复制最关键的 4 条格式规则，其余指回 `SKILL.md`；测试只检查关键锚点，不比对整段文字。
- 退出码：0 正常，1 校验失败，2 输入错误，3 缺依赖，4 部分页失败。

## Step 1 Checklist / 第 1 步检查清单

```bash
# 文本层是否存在
pdftotext -enc UTF-8 file.pdf - | head -40

# 字体与 ToUnicode（uni: no 的 Type 3 字体是位图符号，会丢）
pdffonts file.pdf

# 两套抽取器交叉验证
python - <<'PY'
import subprocess, re
from collections import Counter
from pypdf import PdfReader
p='file.pdf'
a=subprocess.run(['pdftotext','-enc','UTF-8',p,'-'],capture_output=True,text=True).stdout
r=PdfReader(p)
b='\n'.join((pg.extract_text() or '') for pg in r.pages)
n=lambda s: re.sub(r'\s+','',s)
ca,cb=Counter(n(a)),Counter(n(b))
print('only pdftotext:',dict(ca-cb))
print('only pypdf:',dict(cb-ca))
PY

# 查找 LaTeX 源码
find <pdf目录> -maxdepth 3 -type f \( -iname '*.tex' -o -iname '*.typ' \)
```

发现 `uni: no` 的 Type 3 字体、控制字符（U+0001、U+0012 等）、两套工具字符集合不一致时，不能声称字符零错误。

`select_math_pages.py` 的字体判定：白名单覆盖 Computer Modern / AMS、STIX、XITS、Cambria Math、TeX Gyre、Asana、Libertinus，以及任何名字含 `Math` 的字体；**所有 Type 3 字体页也按"需要渲染"处理**——扫描件的 OCR 层和位图符号字体都属于这类，文本层无法可靠还原它们。若输出 `MATH_PAGES=NONE` 但肉眼可见公式（罕见字体），用 `--all-pages` 或手动 `--pages`。

## Text-First Fast Path for Non-Scanned PDFs (Plan A) / 非扫描件文本优先快速路径（方案 A）

文本层可信时使用；图像只做校验，不再每页都渲染、每页都看图。

```bash
S=./scripts                      # run from the skill directory

# 1. 文本层可信：pdffonts 无 uni:no 的 Type 3，pdftotext -layout 无控制字符
# 2. 列出含数学字体的页（CMMI/CMSY/CMEX/Symbol/Type3 等）
python $S/select_math_pages.py file.pdf            # 表格：page / MATH|TEXT / fonts
MATH=$(python $S/select_math_pages.py file.pdf --math-only)   # 如 1,4,7-9

# 3. 纯文字页：直接按 pdftotext -layout 转 Markdown，不渲染、不看图
# 4. 含数学页：只对这些页抽字符、只渲染这些页，200 dpi
python $S/extract_chars.py file.pdf --pages $MATH
python $S/render_pages.py file.pdf --dpi 200 --pages $MATH --out tmp

# 5. 模糊处用 400 dpi 局部 crop（坐标以 200 dpi 为基准）
python $S/render_pages.py file.pdf --dpi 400 --crop-dpi 200 --crop x,y,w,h --pages N --out tmp
```

视觉调用只覆盖含数学页，纯文字页跳过。校验命令与扫描件路径一致（依赖装在仓库根目录，无需 `NODE_PATH`）。

## Scanned Fast Path (minimal vision calls) / 扫描件快速路径（视觉调用最小化）

扫描件转写 100% 靠图像，比非扫描件慢。按下面流程把视觉调用压到 1 次全页 + 最多 2 次局部，避免重复整页重渲。

```bash
S=./scripts                      # run from the skill directory

# 1. 判断是否扫描件
pdfimages -list file.pdf | head       # 1-bit jbig2/stencil 大图 + HiddenHorzOCR 字体 = 扫描件
# 扫描件跳过 extract_chars.py（坐标来自 OCR 层，不可信）

# 2. 一次 300 dpi 全页，一次视觉转写
python $S/render_pages.py file.pdf --dpi 300 --out tmp
# 看 p-1.png，转写能读的部分，记下看不清公式区的 300dpi 像素坐标 x,y,w,h

# 3. 局部高分辨率重渲（只渲看不清的区，不整页重来）
python $S/render_pages.py file.pdf --dpi 500 --crop x,y,w,h --out tmp --pages 1
# 输出 tmp/crop-x_y_w_h-500dpi-1.png；--crop 坐标默认以 300dpi 为基准，脚本自动换算到 500dpi
# 文件名带区域坐标和 dpi，同一目录下多次 crop 不会互相覆盖；可用 --prefix 自定义
# 最多做 2 次局部，仍看不清才升到 600 dpi
# 低清整页看反的下标（如 A_i 与 A_j）必须用这类局部图确认后再定稿
```

校验三条命令串成一条跑，省去反复切换：

```bash
python $S/check_markdown.py out.md && \
node $S/validate_formulas.js out.md && \
node $S/simulate_markdown.js out.md
```

也可以用 `python $S/pdfmath.py check out.md` 一次跑完三条，退出码相同。

## Character-Level Fields / 字符级数据字段的含义

`extract_chars.py` 输出：`y`（基线纵坐标）、`x`（横坐标）、`sz`（字号）、字体名、文本。
- `y` 差约 7pt 且字号缩小 → 上标；`y` 更低且字号缩小 → 下标。
- 分子分母 x 中心对齐、y 分离 → 分式。
- `lim` 下标在正下方 → `\lim_{}`。
- 阅读顺序不能直接照抄文本流，必须按坐标重排。

## Formula Transcription Conventions / 公式转写写法约定

| 来源 | 输出写法 |
|---|---|
| 分式 | `\frac{分子}{分母}` |
| 上下标 | `x^{1/x}`、`b_1^x` |
| 极限 | `\lim_{x\to a}`、`\lim_{n\to\infty}` |
| 导数 | `f'(x)`、`(f')'(a)`、重音保留 |
| 条件问号 | `\stackrel{?}{=}` |
| liminf/limsup | `\varliminf` / `\varlimsup` |
| 绝对值 | `\lvert x\rvert`、`\left\lvert…\right\rvert` |
| 求值竖线 | `\Big\rvert_{x_0}` |
| 限制记号 | `f\rvert_{[x,y]}` |
| 分段函数 | `\begin{cases}...\end{cases}`（整块写在一行） |
| 编号 | `\qquad (10.17)`，不用 `\tag` |

## Non-Text Content (images) / 非文本、非公式内容（图像）

二维码、插图、印章等图像不解析、不转写、不展开描述。只在成品里写一句提示，例如：

```
（此处有二维码，请查看原 PDF）
```

## Pitfalls and Lessons / 已踩过的坑

1. **过早结论**：第一次检查只看 U+FFFD 就宣称"字符零错误"。跨工具对比后发现 `pdftotext` 丢 `↦`、`√`、`∑`，Type 3 符号变成控制字符。教训：没有交叉验证就不要说"保证"。
2. **OCR 误识别**：`θ`→`0`、`x`→`α`、`∞`→`+8`、`(f′)′(a)`→`(f')(a)`、`L’Hôpital`→`L'Hopital`。公式密集页必须排除 OCR。
3. **图像才有的信息**：题目里等号上方的 `?`（`\stackrel{?}{=}`）是考点，纯文本只给孤立 `?`。图像校对不可省。
4. **`\tag` 红色错误**：预览器把 `$$` 拆成两个 `$`，报 `\tag works only in display equations`。改 `\qquad (n.m)`。
5. **字面 `|` 拆行**：`$|\gamma(x)-a|<|x-a|<\delta$` 被拆成多行，`\left`/`\right` 失配。改 `\lvert`/`\rvert`。注意 `\lvert` 后紧跟字母要加空格。
6. **跨行 `$$` 导致整段红色源码**：两个 `cases` 块跨行写，从那一题到文件末尾全被当源码。把所有显示公式压成单行。`aligned`、`cases` 等环境内部也用 `\\` 压缩到同一行，不能把 `$$` 拆到多行。`check_markdown.py` 会自动抓出跨行 `$$`。
7. **验证脚本自身有 bug**：第一版 KaTeX 校验正则把 display 当 inline，报了假的 `\tag` 错误。报错先怀疑验证器。
8. **交付物混入自我质疑**：正文里留下 "Wait — the second line divides..." 这类自我对话，以及写错后重复的公式行。交付前必须 grep `Wait|TODO|FIXME|will divide|我写错`。不要把 `test` 加回自动检查：它是正常数学词（ratio test、comparison test），只会制造误报。
9. **源文档笔误忠实保留**：原文若有一处笔误（例如区间并集漏写一个端点），核对 PDF 后保持原样，不擅自修正；只在交付说明里标注"原文疑似笔误"，由用户决定是否改。
10. **扫描件文本层是劣质 OCR**：`HiddenHorzOCR` 字体的 PDF，所谓"文本层"是 OCR 垃圾（`a仇＝盖`、`芦（盖，a，从）无s`），字符级坐标来自 OCR 层不可信。放弃 `extract_chars.py`，转写 100% 靠 300 dpi 图像 + 500 dpi 局部放大。先用 `pdfimages -list` 看是否有 1-bit jbig2 内嵌图来判断是否扫描件。
11. **脚注圆圈数字 `①` 的 KaTeX 警告**：公式内写 Unicode `①` 触发 `unknownSymbol`/`symbolNotInFont`；`\textcircled{1}` 在数学模式触发 `mathVsTextAccents`。**唯一零警告写法：`\text{\textcircled{1}}`**（放进 `\text{}` 文本模式）。
12. **长除法竖式 / array 环境**：`\cline` KaTeX 不支持（用 `\hline`）；array 列定义 `{r|l}` 的字面 `|` 会被静态检查抓，竖线改用单元格里的 `\big\vert`，例如 `x^2-3x+1\ \big\vert\ & 3x^3+\cdots`；对齐用 `\phantom{...}`（支持）；整个 array 压成单行 `$$...$$`。
13. **题号单独占一行会变成空列表项**：Markdown 把单独一行的 `1)` 渲染成 `<ol><li></li>`，题号与下一行的公式脱节。题号一律写成加粗文本 `**1)**` 或 `**1.**`，不依赖列表语法（也避免自动重编号）。注意 `1. 正文内容` 同行写法是正常的，可保留；`check_markdown.py` 只抓"裸题号单独一行"。
14. **KaTeX 的 `array` 不支持 `@{...}` 列对齐**：`\begin{array}{c@{\quad}c}` 会报 `Unknown column alignment: @`。改用普通列定义（如 `cc`），在单元格里写 `\quad` 做间距。嵌套标签 array 的空行用 `\phantom{0}` 占位，避免 `Too few columns specified in the {array} column argument` 警告。每一行 `&` 的个数必须和列定义严格一致——少一个 `&` 就会触发该警告（定位方法：逐个 display 公式用 `strict:'warn'` 渲染，看警告对应第几块）。
15. **低清整页会看反下标**：像"$A_j$ 部门生产 1 单位所需 $A_i$ 部门产品"这类句子，在 300 dpi 整页缩略图里很容易读成相反的下标。凡语义依赖的 $i/j$、$m/n$ 等下标，必须用 500 dpi 局部图确认后再定稿。

## Validation Commands / 校验命令

```bash
python scripts/check_markdown.py *.md
node scripts/validate_formulas.js file.md
node scripts/simulate_markdown.js file.md
```

三项都必须 0 问题、0 警告。报告公式数（display + inline）和 0 错误结果。
