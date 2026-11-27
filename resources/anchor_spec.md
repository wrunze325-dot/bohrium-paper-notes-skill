# 锚点规范（anchor spec）

本 Skill 的全部可核验性都压在"锚点"上：**笔记里每一条内容都必须能回到 parse_paper.py 真实解析出来的位置**。
锚点不是引用文献，而是"这段话出自论文的哪个段落单元"。

## 1. 锚点类型

| 形式 | 来源 | 指向 | 例 |
|---|---|---|---|
| `p001` … `pNNN` | `paper.json.paragraphs[]` | 一个段落单元（含页码、bbox、所属章节） | `p045` = p.3 编码器段 |
| `S1` … `SN` | `paper.json.sections[]` | 一个章节 | `S13` = 4 Why Self-Attention |
| `f1` … `fN` | `paper.json.figures[]` | 一张图（图注为文本） | `f1` = Figure 1 p.3 |
| `t1` … `tN` | `paper.json.tables[]` | 一张表（图注为文本） | `t2` = Table 2 p.8 |
| `e1` … `eN` | `paper.json.equations[]` | 一个公式块 | `e1` = Eq.(1) p.4 |

规则：

1. **只能使用 paper.json 里存在过的 id**。自造 `p999`、`fig1`、`p12-13` 一律判 V05 失败。
2. 段落单元已经做过跨页/跨栏断段合并（`merged` / `cross_page` 字段），因此一段跨页仍是一个 pid，用 `page` + `page_end` 表示。
3. 图表公式用 `aid` 锚定；表格单元格不单独编号，正文中的数值请锚到"引用该表的那段文字"或表图注本身。
4. 章节锚 `S*` 只在描述"整节结构"时用；具体论断请用段落锚。

## 2. quote（原文片段）规则

- quote 必须是**锚定段落里的连续子串**，建议 ≥12 字符、≤300 字符。
- 中文笔记也保留**原文语言**的 quote（机器要用它做子串核验）。中文释义写在 `value`/`text`/`points` 里。
- 允许的差异：大小写、空白折叠、连字符与破折号、引号样式、全半角、PDF 连字（fi/fl）。这些由 `notelib.norm_text` 归一。
- 不允许的差异：删词、改词序、把两段拼成一句、翻译成中文后当 quote。核验器会判 `V06 fail`。
- 判断口径：先 exact（归一后子串），再 loose（去掉所有非字母数字后子串，容忍 PDF 丢空格/丢连字符），都不过即 fail。

## 3. 锚点粒度与数量

| 内容 | 建议锚点数 | 说明 |
|---|---|---|
| 章节 purpose | 1-2 | 指向本节最能代表目的的那段 |
| 一条 claim | 1-3 | 数字/条件分散在多段时可给多个，核验器会按 pid 顺序拼接后匹配 |
| 卡片字段 | 1-3 | reported 必填；partial 写清拼了哪些 |
| 知识点 | 1-2 | 定义与术语首次出现处 |

锚点不是越多越好：**锚点必须覆盖 quote 与数字**，否则 V07 会提示"数字只在全文出现、不在锚定段落内"。

## 4. 核验器怎么判（可自己复现）

```bash
python3 scripts/verify_notes.py --work /app/work        # 人读报告 verify_report.md
python3 scripts/verify_notes.py --work /app/work --json # 机器摘要
```

- `V05`：锚点存在性，`V05.resolution_rate` 应为 1.0。
- `V06`：引文保真，exact+loose 比例即 `V06.fidelity_rate`。
- `V07`：数字保真，笔记里的数值（含 `numbers` 字段）是否出现在锚定段落或全文。
  量级写法按数值归一：`4.5 million` / `450万` / `4.5e6` 视为同一数值；`10^{-9}` 与 `1e-9` 同值。
- 任一 blocking 检查失败 → 退出码 2；只有 major 失败 → 1；全过 → 0。

## 5. 定位回原文（人工复核路径）

1. `anchors.csv`：`anchor,type,sid,page,chars,head`，一行一个锚点。
2. `full.md`：全文分段，每段头有 `<!-- p045 p.3 body -->`，按 pid 搜索即可。
3. `result.json.anchors[]`：每条锚点带 `page`、`excerpt`（原文摘录）与 `used_by`（被哪些笔记引用）。
4. 原始 PDF 页码 = `paper.json.paragraphs[pid].page`；bbox 为 PDF 坐标（左下原点，pymupdf 口径）。

## 6. 已知边角

- **公式块被拆散**：数学密集论文里一个公式常被拆成 p059/p060/p061 多个块。此时用 `e` 锚点 + 段落锚组合，不要声称"公式某某项"这种需要逐符号重建的内容。
- **表格单元格**：多数 PDF 表格的文字会散成多个 body 段。表内数值请锚"图注 + 引用段"，不要编造单元格结构。
- **扫描页**：无文字层时 parse_paper 会给出 `kernel:no_text_layer`，并如实返回 0 段；此时**不要写笔记**，按 SKILL.md 第 8 节报告失败。
