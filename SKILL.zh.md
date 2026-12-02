# PDF 数学公式转 Markdown + LaTeX（中文镜像）

> 本文件是 [SKILL.md](SKILL.md) 的中文镜像，供阅读与对照使用。技能加载器读取的是 `SKILL.md`（英文），修改流程时请两份同步。

## 概述

把 LaTeX 编译或带文本层的 PDF 转成 Markdown + `$...$` / `$$...$$` 公式。核心判断是：**不能把整页线性化成纯文本**。所有符号丢失、阅读顺序错乱、上下标歧义都源于这一步。正确做法是把页面拆成正文层和公式层，公式由字符级数据 + 渲染图双重证据转写。

## 何时使用

- 用户给出含数学公式的 PDF，要求转 txt / Markdown / LaTeX。
- 用户要求先检查"公式识别是否正常"再决定是否转换。
- 用户强调准确率、要求公式不能出错。

## 硬性规则（不可违反）

1. **不用 OCR 识别公式。** 通用 OCR 会把 `x` 认成 `α`、`∞` 认成 `+8`、`(f′)′(a)` 认成 `(f')(a)`。仅在没有文本层且用户明确接受误差时才考虑。
2. **不在验证不充分时说"完全保证"。** 没有 U+FFFD 只说明没乱码，不等于字符映射正确。必须做跨工具对比和图像校对。
3. **输出中禁止字面量 `|`。** Markdown 预览器会把它当表格分隔符，把公式拆成多行并显示红色源码。一律用 `\lvert x\rvert`、`\left\lvert…\right\rvert`、求值用 `\Big\rvert_x`。`\lvert` 后紧跟字母要加空格，否则 KaTeX 当成未知命令。
4. **不用 `\tag`、`\label`。** 预览器常把 `$$` 拆成两个 `$`，触发 `\tag works only in display equations`。编号用 `\qquad (10.17)`。
5. **显示公式 `$$...$$` 必须写在同一行。** 跨行 `$$` 块会让预览器把后续整段内容当红色源码。`cases` 环境用 `\\` 和 `&` 保留结构，但整块压成一行。
6. **交付物里不留自我质疑、TODO、调试文字。** 不确定处用 `<!-- CHECK: ... -->` 显式标注，不静默选一个写法。
7. **先出样张再铺开。** 默认用公式最密集的一页试跑，确认无误后再批量转换；用户已明确要求一次性转完时，可直接批量执行，并在交付时说明样张校对了哪些页。
8. **图像内容不转写。** 二维码、插图、印章等非文本/公式的图像，不解析、不展开描述；只在成品里写一句“此处有……，请查看原 PDF”。
9. **非扫描件文本优先。** 文本层可信时，纯文字页直接用 `pdftotext -layout` 转写，不渲染、不看图；只有含数学的页才渲染并按方案 A 的 200/400 dpi 流程处理。
10. **题号写成 `**1.**`。** 单独一行的裸 `1)` 会被渲染成空列表项，与下一行的公式脱节。

## 工作流

### 第 1 步：检查可行性（不要跳过）

- 先跑 `scripts/check_env.py` 确认 poppler 与 pypdf 就绪；缺依赖时后续命令会以难懂的方式失败。
- **先判断是否扫描件**：`pdfimages -list <pdf>`。若内嵌 1-bit jbig2/stencil 大图、字体含 `HiddenHorzOCR`，则为扫描件——所谓"文本层"是劣质 OCR，完全不可用，字符级坐标不可信。转写 100% 靠图像，直接走第 3 步的扫描件快速路径，跳过第 2 步。
- 非扫描件：确认有文本层（`pdftotext -layout <pdf> -`），查字体（`pdffonts`，Type 3 + `uni: no` 是位图符号，会变控制字符），查同目录及上级目录是否有 `.tex`/`.typ` 源码（有源码才可能零误差），用 `pdftotext` 与 `pypdf` 两套抽取器对比字符集合，差异处即风险点。
- 非扫描件文本层可信（无 Type 3 `uni: no`、无控制字符、两抽取器字符集合一致）时，走**非扫描件文本优先路径（方案 A）**：先 `scripts/select_math_pages.py <pdf>` 列出含数学字体的页；纯文字页只用 `pdftotext -layout` 转写，不渲染、不看图；含数学页才进入第 2/3 步。该脚本把任何 Type 3 字体页都按"需要渲染"处理（扫描件 OCR 层和位图符号字体同属此类）；若输出 `MATH_PAGES=NONE` 但肉眼可见公式，用 `--all-pages` 或手动 `--pages`。
- 向用户报告检查结论，明确哪些路线不可用及原因。默认等用户确认后再转；用户已明确要求直接转换时，报告结论后继续。

### 第 2 步：采集字符级数据（仅非扫描件的含数学页）

运行 `scripts/extract_chars.py <pdf> --pages <math-pages>`，只处理 `select_math_pages.py` 标出的含数学页；纯文字页跳过。得到每个片段的 `y`、`x`、字号、字体名、文本。
字体是结构线索：`CMR`/`CMTI` 多为正文，`CMMI`/`CMSY`/`CMEX` 多为数学符号。
上下标由 y 偏移 + 字号缩小判定，例如 `b_1^x` 的下标和上标 y 差 7.3pt 且字号缩到 8。
分式由分子分母 x 中心对齐、y 分离判定。

### 第 3 步：渲染页面图像

**非扫描件（方案 A，文本优先）**：只渲染含数学页，且降为 200 dpi：

```bash
scripts/render_pages.py <pdf> --dpi 200 --pages <math-pages> --out tmp
```

视觉校对只针对这些页；模糊处用 400 dpi 局部 crop，`--crop` 坐标以 200 dpi 为基准：

```bash
scripts/render_pages.py <pdf> --dpi 400 --crop-dpi 200 --crop x,y,w,h --pages <page> --out tmp
```

纯文字页不渲染、不看图，直接用 `pdftotext -layout` 的转写结果。

**扫描件快速路径**（保持 300/500 dpi 不变，控制视觉调用次数，避免重复全页重渲）：

1. 一次 300 dpi 全页：`scripts/render_pages.py <pdf> --dpi 300 --out tmp`
2. 一次全页视觉转写，把看不清的公式区坐标 $(x,y,w,h)$ 记下来（300 dpi 像素坐标）。
3. 局部高分辨率重渲，只渲那些区域：
   `scripts/render_pages.py <pdf> --dpi 500 --crop x,y,w,h --out tmp`
   `--crop` 坐标默认以 300 dpi 为基准，脚本自动按 `--crop-dpi`/`--dpi` 比例换算，输出 `crop-*.png` 不覆盖全页图。
4. 局部图确认细节后完成转写。

整页视觉调用控制在全页 1 次 + 局部最多 2 次；不要为了一个公式把整页重渲成 500 dpi。

### 第 4 步：逐页图像校对与语义转写

- 对已渲染的页（非扫描件的含数学页；扫描件的全部页）用视觉检查工具逐页读取渲染图，逐题/逐段转录。纯文字页直接按 `pdftotext -layout` 转写。
- 图像用来抓纯文本必丢的信息：`\stackrel{?}{=}`、liminf/limsup 上下横线（`\varliminf`/`\varlimsup`）、分数结构、重音、Type 3 符号。
- 规则负责结构（`\frac{}{}`、`^{}`、`_{}`、`\lim_{}`），语义歧义（如 `h2` 是 `h^2` 还是 `h_2`）靠数学上下文判断。
- 低清整页容易看反上下标（如 $A_i$ 与 $A_j$ 分别在“生产”和“所需”后面）。凡影响语义的下标/指数，必须用局部放大图确认后再定稿，不能凭整页缩略图猜。
- 保持原 PDF 的结构：编号、bullet、分段函数、定理/证明布局。原文有明显笔误也忠实保留，不擅自改。

### 第 5 步：静态检查

运行 `scripts/check_markdown.py <file.md>`，检查字面 `|`、`\tag`/`\label`、跨行 `$$`、控制字符、残留调试词。发现问题先修。

### 第 6 步：公式校验

KaTeX / markdown-it 由仓库根目录的 `package.json` 锁定版本，`npm install` 一次即可跨任务复用；Node 从脚本位置向上查找 `node_modules`，不需要 `NODE_PATH`（依赖装在别处时才设 `NODE_PATH=<dir>/node_modules`）。运行 `scripts/validate_formulas.js <file.md>`。
必须 0 失败、0 警告；若有失败或警告，按报错修正后重跑。同时用 markdown-it 做渲染模拟，确认没有红色错误。

### 第 7 步：交付

- 只清理每份 PDF 自己的渲染临时目录（非扫描件 200/400 dpi，扫描件 300/500 dpi）和样张；固定的 npm 依赖目录保留复用。
- 会看到"删除一大堆文件"是因为中间产物多：每页至少 1 张全页图 + 最多 2 张局部图，早期做法还把 `node_modules` 也装在每份临时目录里。它们都不是交付物，交付只保留 `.md`。
- 报告页数、公式数、校验结果，以及过程中修正的问题。
- 不承诺"零误差"，明确说明已做的验证和仍存在的局限。

## 可选：确定性 CLI

`scripts/pdfmath.py` 把第 1–3 步和第 5–6 步里机械的部分收成四个子命令。它不调用任何模型：`prepare` 只搭工作区，第 4 步的语义转写仍然由 agent 或人完成。

```bash
python scripts/pdfmath.py inspect input.pdf           # 路线、数学页、候选样张页
python scripts/pdfmath.py prepare input.pdf -o work/  # text/、chars/、img/、manifest.json、NEXT_STEPS.md
python scripts/pdfmath.py crop input.pdf --page 3 --region 300,900,800,120 --dpi 400 -o work/
python scripts/pdfmath.py check output.md             # 静态 + KaTeX + 预览，可直接进 CI
```

`prepare` 是幂等的：源文件和参数没变时复用已有图片，`--force` 才重渲。`manifest.json` 里的候选样张页只是建议，不阻断批量，可用 `--sample-page` 覆盖。退出码：0 正常，1 校验有问题，2 输入错误，3 缺依赖，4 部分页渲染失败。

下面列出的单脚本仍是参考实现，CLI 只负责编排它们。

## 脚本

- `scripts/check_env.py` — 检查 poppler、pypdf、node 与 KaTeX 依赖是否就绪。
- `scripts/select_math_pages.py` — 用 pypdf 按页统计字体，列出含数学字体的页（非扫描件方案 A 用）。
- `scripts/extract_chars.py` — 用 pypdf 输出字符级字体/字号/坐标数据。
- `scripts/render_pages.py` — 用 pdftoppm 批量渲染页面为 PNG。
- `scripts/check_markdown.py` — Markdown 输出安全检查（静态分析，无第三方依赖）。
- `scripts/validate_formulas.js` — KaTeX 严格校验所有 display/inline 公式（需 `npm i katex`）。
- `scripts/simulate_markdown.js` — markdown-it 渲染模拟，抓预览里的红色公式错误（需 `npm i katex markdown-it`）。
- `scripts/pdfmath.py` — 确定性 CLI：`inspect`、`prepare`、`crop`、`check`（见上）。
- `scripts/pdfmath_lib.py` — CLI 与单脚本共用的页码解析、扫描件判定、字符抽取和渲染逻辑。

详细命令、错误案例和工具对比见 `references/pipeline.md`。

## 关于"完全保证"

唯一真正零误差的路径是拿到权威源（`.tex` 源码）。任何自动识别或模型转写都有错误率。当用户要求"完全保证"时，先说明这一点，再让用户选择：提供源码 / 接受带显式标记的最佳努力 / 换用具备结构化解析能力的工具或平台再试。不要绕开这个判断直接开工。
