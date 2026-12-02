# pdf-math-to-markdown

[English](README.md) · 简体中文

把公式密集的 PDF（讲义、习题、论文）转成 Markdown + LaTeX 的 Agent Skill。适用于带文本层的 LaTeX 产物，也支持扫描件（纯图像路径）。

## 为什么不是"PDF 直接转文本"

把整页线性化成纯文本会同时丢掉三样东西：分数结构、上下标的归属、以及只存在于图像里的记号（等号上方的 `?`、liminf 的上横线）。本项目把页面拆成正文档和公式层：

- **文本层可信**：`pdftotext -layout` 直接转写，不渲染、不看图。
- **含数学的页**：字符级坐标（字体、字号、x/y）+ 200 dpi 整页图 + 400 dpi 局部放大，互相印证。
- **扫描件**：跳过字符层（OCR 坐标不可信），走 300 / 500 dpi 图像路径。
- **成品**：KaTeX 严格校验，必须 0 失败、0 警告才算完成。

## 安装

### 1. poppler（必需）

提供 `pdftotext` / `pdftoppm` / `pdffonts` / `pdfimages` / `pdfinfo`。

| 平台 | 命令 |
|---|---|
| Debian / Ubuntu | `sudo apt install poppler-utils` |
| macOS | `brew install poppler` |
| Windows | `scoop install poppler`，或下载 poppler-windows 并把 `bin` 加入 `PATH` |

### 2. Python 3.8+

```bash
pip install -r requirements.txt
```

### 3. Node 18+（只用于公式校验）

```bash
npm install
```

### 4. 自检

```bash
python scripts/check_env.py
```

会逐项列出 python / pypdf / 五个 poppler 工具 / node / katex 的状态，缺什么直接给安装提示。

## 快速开始

```bash
# 0. 自检（缺依赖时后面的命令会以难懂的方式失败）
python scripts/check_env.py

# 1. 判断哪些页含数学公式（纯文字页不需要渲染）
python scripts/select_math_pages.py file.pdf

# 2. 只对含公式的页抽字符、渲染 200 dpi
python scripts/extract_chars.py file.pdf --pages 1,4,7
python scripts/render_pages.py file.pdf --dpi 200 --pages 1,4,7 --out tmp

# 3. 看不清的公式做局部放大（坐标以 200 dpi 像素为基准）
python scripts/render_pages.py file.pdf --dpi 400 --crop-dpi 200 \
    --crop 300,900,800,120 --pages 1 --out tmp

# 4. 校验成品（三项都要 0）
python scripts/check_markdown.py out.md
node scripts/validate_formulas.js out.md
node scripts/simulate_markdown.js out.md
```

完整的决策流程（含扫描件路径、渲染预算、逐页校对要求）见 [SKILL.md](SKILL.md)（英文）或 [SKILL.zh.md](SKILL.zh.md)（中文），以及 [references/pipeline.md](references/pipeline.md)。

### 可选：一条命令做预处理

`scripts/pdfmath.py` 把第 1–3 步里机械的部分和第 4 步的校验收成子命令。它不调用任何模型，语义转写仍然由 agent 或你完成。

```bash
python scripts/pdfmath.py inspect file.pdf            # 路线、数学页、候选样张页
python scripts/pdfmath.py prepare file.pdf -o work/   # text/、chars/、img/、manifest.json、NEXT_STEPS.md
python scripts/pdfmath.py crop file.pdf --page 3 --region 300,900,800,120 --dpi 400 -o work/
python scripts/pdfmath.py check out.md                # 静态 + KaTeX + 预览
```

`prepare` 是幂等的，`--force` 才重渲。候选样张页只是建议，不阻断批量，可用 `--sample-page` 覆盖。退出码：0 正常，1 校验有问题，2 输入错误，3 缺依赖，4 部分页渲染失败。

## 示例

`examples/` 里是一份自包含的样例：`sample.tex` 编译得到 `sample.pdf`，转换结果在 `sample.md`。

```bash
python scripts/check_markdown.py examples/sample.md
node scripts/validate_formulas.js examples/sample.md
```

样例 PDF 由本仓库的 `.tex` 编译生成，不涉及第三方版权。

## 目录结构

```
SKILL.md               English skill entry: workflow, hard rules, branches
SKILL.zh.md            同一份内容的中文镜像
references/pipeline.md 完整命令、字段含义、已踩过的坑
scripts/
  check_env.py         环境自检（poppler / pypdf / node / KaTeX）
  select_math_pages.py 按字体标出含数学的页
  extract_chars.py     字符级字体/字号/坐标导出
  render_pages.py      整页与局部 crop 渲染
  check_markdown.py    Markdown 静态安全检查（无第三方依赖）
  validate_formulas.js KaTeX 严格校验
  simulate_markdown.js 预览器渲染模拟（抓红色公式）
  pdfmath.py           确定性 CLI：inspect / prepare / crop / check
  pdfmath_lib.py       共用的页码解析、扫描件判定、字符抽取、单页渲染
examples/              自带源码的样例 PDF 与参考输出
tests/                 回归测试（页码解析、crop 命名、误报、字体识别、加密 PDF、CLI）
```

## 输出约定（这些限制都是有原因的）

| 约定 | 原因 |
|---|---|
| 不用字面竖线，改用 `\lvert ... \rvert` | 预览器把竖线当表格分隔符，公式被拆成多行 |
| 不用 `\tag` | 预览器把 `$$` 拆成两个 `$` 时，`\tag` 直接报错；编号写 `\qquad (0.1)` |
| `$$...$$` 必须写在同一行 | 跨行会让后面整段变成红色源码 |
| 题号写 `**1.**` | 单独一行的 `1)` 会被渲染成空列表项，和下一行公式脱节 |
| 成品里不留 TODO / 调试文字 | `check_markdown.py` 会拦 |

## 测试

```bash
python -m unittest discover -s tests -v
```

测试覆盖几处真实回归：`--pages 1,5,9` 被误当成 1–9 全渲染、不同区域 crop 互相覆盖、`latest` 之类的普通单词被误报、Latin Modern / Cambria Math 漏判、加密 PDF 无提示。另外覆盖 CLI 工作区生成、候选样张页选择，以及 `NEXT_STEPS.md` 里复制的四条规则仍与 `SKILL.md` 一致的轻量检查。CI 另外会对 `examples/sample.md` 跑三个校验器。

## 已知限制

- **没有 `.tex` 源码就没有零误差**。任何自动转写都有错误率，成品里的不确定处用 `<!-- CHECK: ... -->` 显式标注。
- `select_math_pages.py` 靠字体名判断是否含数学。白名单覆盖 Computer Modern / AMS、STIX、XITS、Cambria Math、TeX Gyre、Asana、Libertinus 以及所有名字含 `Math` 的字体；未收录的罕见字体仍可能漏判，此时用 `--all-pages` 或手动指定 `--pages`。
- 表格结构不保留，只按阅读顺序转写文字与公式。
- 扫描件路径依赖视觉模型逐页读图，速度明显慢于文本层路径。

## License

MIT，见 [LICENSE](LICENSE)。
