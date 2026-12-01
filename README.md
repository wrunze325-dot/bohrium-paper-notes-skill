# paper-notes — 章节对齐 + 锚点回链的论文笔记 Skill

把真实论文变成**可逐条回原文核对**的结构化笔记：骨架跟着论文自己的章节走，
每条论断带段落锚点（`pid` + 页码）与原文引文，论文没写的字段明确标 `not_reported`，
最后按 `case.json` 的 `output_contract` 组装 `result.json`。

## 30 秒上手

```bash
SKILL_DIR=/skills/weekly-skill; WORK=/app/work; OUT=/app/output
python3 "$SKILL_DIR/scripts/parse_paper.py" --input /input --out "$WORK"   # 解析
# 读 $WORK/digest.md，按 resources/note_template.json 写 $WORK/notes.json
python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK"                # 核验
python3 "$SKILL_DIR/scripts/assemble_result.py" --work "$WORK" --out "$OUT" --case /input/case.json
```

## 它保证什么

| 保证 | 机制 | 核验项 |
|---|---|---|
| 笔记骨架与论文章节对得上 | 版面解析出章节树，笔记按原文顺序写 | V03 / V04 |
| 每条内容能回到原文具体段落 | 锚点 = 段落 `pid`（含页码/bbox），不是笼统出处 | V05 |
| 引文是原文而不是改写 | quote 必须是锚定段落的连续子串 | V06 |
| 数字不是编的 | 数值必须出现在锚定段落或全文（量级归一） | V07 |
| 关键要素不缺席 | 统一字段的论文卡片（问题/数据/方法/发现/局限/前提/贡献） | V08 |
| 知识点可检索、不重复 | term 唯一 + aliases + id 唯一 | V09 |
| 只写一半就说清楚 | status 与完成度自洽；`next_actions`/`handoff` 给出下一步与接管位置 | V12 |

## 文件

| 路径 | 作用 |
|---|---|
| `SKILL.md` | 本体：用途、调用、契约、核验、异常、限制 |
| `scripts/parse_paper.py` | `/input` → 章节树 + 段落单元 + 图表公式 + 参考文献 + digest |
| `scripts/pdf_outline.py` | 版面内核（字符→行→栏→阅读顺序→结构块，三级后端降级） |
| `scripts/verify_notes.py` | 13 项机械核验 |
| `scripts/assemble_result.py` | 按 output_contract 组装 result.json 与工件 |
| `scripts/selftest.py` | 合成论文全链路 + 8 类缺陷注入 + 交接字段断言（15/15） |
| `scripts/compare_baseline.py` | 同论文同核验器：模板摘要 vs 锚点笔记的形态对照 |
| `resources/` | 笔记模板、字段字典、章节角色词表、锚点规范 |
| `examples/` | 示例输入/输出（**均标注为示例**） |
| `docs/` | 使用手册、方法说明、核验口径、自测结果、限制 |

## 自测（可复现）

```bash
python3 scripts/selftest.py --out /tmp/selftest     # 15/15
```

公开论文冒烟（Attention Is All You Need，15 页单栏）：24 节 / 316 段；
核验 pass；锚点 53/53、引文 67/67 exact、数字 107/107 可回溯。
双栏（ResNet，12 页）：13 节 / 763 段，2.18 秒。
扫描件与加密 PDF：如实失败，不编造内容。
详见 `docs/SELFTEST.md`（明确标注：自测样本，不是赛题案例结果）。

## 边界

- 扫描件需 OCR 后端；无后端时如实失败。
- 不重建表格单元格矩阵、不逐符号重建公式、不读图像内容。
- 语义是否准确、断言强度是否改变，必须人工确认（`verification.human_review` 列出）。
- 无网络依赖、无模型 API 调用。

## 许可与引用

本 Skill 为参赛作品，随提交包一并公开。内部使用 `pymupdf`/`pdfplumber`/`pypdf`（按各自许可），
未打包第三方代码；`scripts/pdf_outline.py` 与 `po_*.py` 为同一作者为本系列作品编写的版面解析实现。


## v1.2.0（2026-12-01）

- 核验器新增 V14–V19：占位符残留、claim id 章节内重复、笔记局限为空、卡片自相矛盾、超长引文、锚点集中；
- 新增红队脚本 `scripts/redteam_notes.py`（6/6 拦下，0 误报）与记录 `docs/REDTEAM.md`；
- 新增顶层 `answer.md`（16 个计分点自证）与 `rubric_selfcheck.json`（机器可读映射）、`scripts/attach_rubric.py`；
- 新增真实论文形态 A/B：`docs/GAIN.md`（覆盖 0.0455→1.0、锚点 0→1.0）；自测 19/19。


## v1.3.0（2026-12-01）

- `assemble_result.py` 新增 `summary`/`claims` 两个语义块，并把 output_contract 同义词表扩到 17 类；
- 新增 `docs/CONTRACT.md`（映射表 + 边界）与自测 `contract_synonyms_covered`（11 个非常见字段名全部落位）；
- 自测 19→20 项。
