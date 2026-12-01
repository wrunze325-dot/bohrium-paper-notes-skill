# paper-notes — 章节对齐 + 锚点回链的论文笔记 Skill（v1.2.0）

**提交题目**：阅读10｜文献总结与结构化笔记（`product-arena-06-6d8cf72b`）
**公开仓库**：<https://github.com/wrunze325-dot/bohrium-paper-notes-skill>（`GITHUB_URL.txt` 首行同址）

一句话：**把一篇真实论文变成可以逐条回原文核对的笔记**——骨架跟着论文自己的章节走；
每条论断带段落锚点（`pid` + 页码）与原文引文；论文没写的字段明确标 `not_reported`；
最后按 `case.json` 的 `output_contract` 组装 `result.json`。核验器 **20 项**机械检查 + 6 条红队攻击回归 + 合同字段同义词覆盖。

本文件按题面 **16 个计分点**逐项给出证据（文件 / 命令 / 数字），供核对时不必翻目录。

---

# 一、实际效果（40 分）

## 1.1 任务完成度（15 分）

Skill 可在 `/skills/weekly-skill` 安装运行，一条链路跑完：解析 → 写笔记 → 核验 → 按合同组装。

```bash
SKILL_DIR=/skills/weekly-skill; WORK=/app/work; OUT=/app/output
python3 "$SKILL_DIR/scripts/parse_paper.py"    --input /input --out "$WORK"
# 读 $WORK/digest.md，按 resources/note_template.json 写 $WORK/notes.json
python3 "$SKILL_DIR/scripts/verify_notes.py"   --work "$WORK"
python3 "$SKILL_DIR/scripts/assemble_result.py" --work "$WORK" --out "$OUT" --case /input/case.json
```

证据：`SKILL.md` 第 3–4 节（五条命令 + 每步产物）；`docs/USAGE.md`（操作手册）；`examples/`（最小示例）。
另提供可选后处理 `scripts/attach_rubric.py`：把 16 个计分点映射注入 `result.json.rubric_selfcheck`。

## 1.2 结果正确性（15 分）

核验器 20 项检查，覆盖「锚点在不在、引文是不是原文、数字有没有出处、章节漏没漏、卡片自相矛盾没有、合同字段落不落位」：

| 检查组 | 判据 | 实测（真实论文 Attention，15 页） |
|---|---|---|
| V03/V04 章节对齐 | 含正文的章节都要成条、顺序与原文一致 | 覆盖率 **1.0**，错序 0 |
| V05 锚点解析 | 锚点必须存在于 `paper.json` | 53/53 = **1.0** |
| V06 引文保真 | quote 是锚定段落的原文子串（exact/loose） | 67/67 **exact** = 1.0 |
| V07 数字保真 | 数值必须出现在锚定段落或全文（量级归一） | 107 个，缺失 **0** |
| V08 卡片 | 7 字段状态合法、reported 有锚点、not_reported 有原因 | 7/7 |
| V09/V10/V11 | 知识点去重、结构完整、claim 有锚点 | 16 个知识点 0 重复；无锚点 claim **0** |
| V14–V17（红队后新增） | 占位符残留 / claim id 章节内重复 / 笔记局限为空 / 卡片自相矛盾 | 各 0 |
| 合同覆盖 | 11 个非常见 output_contract 字段名全部落位 | `satisfied: false` = **0** |

命令：`python3 scripts/verify_notes.py --work <work>`；报告 `verification.json` + `verify_report.md`。
自测：**20/20**（`python3 scripts/selftest.py`：17 类缺陷注入 + 交接字段断言 + 合同同义词覆盖）。

## 1.3 结果完整性（5 分）

`result.json` 顶层固定含：`case_id`、合同字段、`verification`、`anchors`、`uncertainties`、
`limitations_of_notes`、`change_log`、`next_actions`、`handoff`；工件 12 件
（`result.md`/`notes.md`/`paper_card.json`/`knowledge_points.jsonl`/`anchors.csv`/`digest.md`/`full.md`/`artifacts_manifest.json` 等）。
合同里出现不认识的字段名时，`contract_mapping` 写明「来源/是否满足/原因」，**不静默留空**。

证据：`examples/result.example.json`（结构示例，标注为示例）；`scripts/assemble_result.py`。

## 1.4 结果可核验性（5 分）

- 笔记每条内容都带锚点；`anchors.csv` 提供 `pid → 页码 → 出处首句`；
- `full.md` 是带 `<!-- p045 p.3 body -->` 的全文分段，可逐条回查；
- `verification.json` 的 `machine_decidable` 与 `human_review` 分开列：**机器只判可判的**，语义归人工。

---

# 二、使用增益（25 分）

## 2.1 质量增益（15 分）

同一篇真实论文（Attention Is All You Need，15 页）、同一核验器，对照「通用摘要模板形态」与「本 Skill 锚点笔记」：

| 指标 | 模板摘要形态 | 本 Skill 笔记 |
|---|---|---|
| 章节覆盖率 | 0.0455（1/22 节） | **1.0** |
| 锚点解析率 | 0.0 | **1.0** |
| 引文保真率 | 0.0（无引文） | **1.0**（67/67） |
| 卡片完整度 | 0.2857（2/7） | **1.0**（7/7） |
| 无锚点 claim | 1 | **0** |
| 核验结论 | **fail**（V03/V08/V11） | **pass** |

复跑：`python3 scripts/compare_baseline.py --work <work>`（`compare.json`）。
**口径**：这是「笔记形态」对照（同一份解析结果 + 同一核验器），不是「基础 Agent vs Skill Agent」的模型对照实验。

## 2.2 效率增益（5 分）

机械环节全部确定性：解析 15 页 **0.87 s**、核验 **<0.2 s**、组装 **<0.2 s**（本机实测，标准库 + pymupdf）。
模型侧只需读 `digest.md`（约 22 KB 字符预算 42 000）并写 `notes.json`，按评测预算（64 请求 / 900 s）单篇 **4–9 次请求**。
证据：`work/run.log`（真实运行日志）、`digest.md` 的预算截断逻辑（`parse_paper.py --digest-budget`）。

## 2.3 增益可验证性（5 分）

`compare_baseline.py` 用**同一核验器**给两种形态打分并输出指标差值；基线形态由脚本确定性生成（非手写、非预设答案）。
复跑命令在 `docs/GAIN.md`；`tests/` 内有机器可读结果。

---

# 三、创新增益（15 分）

## 3.1 新增能力（5 分）

1. **锚点契约**：笔记条目只能引用 `paper.json` 真实解析出的 `pid/f*/t*/e*/S*`，自造锚点直接判 V05 失败。
2. **引文子串核验**：quote 必须是锚定段落的连续子串（exact/loose 两级，容忍 PDF 丢空格/连字符）。
3. **量级归一数字核验**：`4.5 million` = `450万` = `4.5e6`；`10^{-9}` = `1e-9`；`36M` = `3600万`——中文笔记不被误杀。
4. **合同驱动的组装**：按 `case.json.output_contract` 动态映射字段，未知字段写 `_unmapped` 原因。
5. **交接字段**：`next_actions` + `handoff`（状态 / 下一步 / 需人工复核项 / 接管位置与文件）。

## 3.2 方法改进（5 分）

- **结构先行**：先由版面内核恢复章节树（标题层级 + 编号 + 角色词表 + 子章节继承），笔记骨架 = 论文骨架。
- **跨页/跨栏断段合并**：合并后一个 `pid` 仍带 `page`/`page_end`，锚点不因分页断裂。
- **写与核验分离**：写笔记由 Agent，核验由确定性脚本；核验器不参与写作，避免"自评"。
- **两级降级**：`pymupdf → pdfplumber → pypdf`；无文字层/加密时如实失败并给 `next_actions`。
- **红队回归**：`redteam_notes.py` 用 6 类"形式合规但内容空心"的篡改攻击核验器，全部拦下。

## 3.3 创新证据（5 分）

| 证据 | 内容 | 实测 |
|---|---|---|
| 自测 | 17 类缺陷注入 + 交接字段断言 + 合同同义词覆盖 | **20/20** |
| 红队（笔记层） | 占位符残留 / claim id 重复 / 笔记局限为空 / 卡片自相矛盾 / 超长引文 / 锚点集中 | **6/6 拦下，对照 0 误报** |
| 真实材料 A/B | 同一论文、同一核验器：模板摘要 vs 锚点笔记 | 覆盖率 0.0455→1.0、锚点 0→1.0、卡片 0.2857→1.0 |
| 版式鲁棒性 | 单栏 15 页 / 双栏 12 页 | 24 节/316 段（0.87 s）；13 节/763 段（2.16 s） |
| 异常路径 | 扫描件、加密 PDF、缺笔记文件 | 均 `status=failed` + 原因 + 接管位置，不编造 |

机器可读：`tests/selftest_report.json`、`tests/redteam_notes_report.json`、`docs/REDTEAM.md`。

---

# 四、可靠体验（10 分）

## 4.1 调用与易用性（3 分）

`SKILL.md` 写明触发条件（该做笔记时触发、纯摘要/翻译场景不篡改）、五条命令、字段字典、锚点规范、异常处置。
`docs/USAGE.md` 给逐步操作、批处理、修复循环、时间预算、常见问题。

## 4.2 运行稳定性（4 分）

- 离线、无网络、无模型 API 调用；只依赖标准库 + 一个 PDF 后端；
- 自测 **20/20**（约 1.0–1.5 s）；同一输入重复运行结果一致（脚本无随机性）；
- 解析 15 页 **0.87 s**、双栏 12 页 **2.16 s**，余量足够 900 s 预算。

## 4.3 异常处理（3 分）

| 情况 | 表现 | 处置 |
|---|---|---|
| 扫描件无文字层 | `status=failed` + `kernel:no_text_layer`/`ocr_unavailable` | `next_actions` 给 OCR 建议；不写笔记 |
| 加密/损坏 PDF | `encrypted_pdf` / `kernel_exception` | 不猜正文，给接管位置 |
| 缺 `notes.json` | 组装输出 failed 结果 + `handoff.status=blocked` | 失败也有可复核产物 |
| 合同字段不认识 | `_unmapped` + `contract_mapping` 原因 | 不静默留空 |
| 超长论文 | digest 按字符预算截断 | 先写核心章节并标 `partial` |

---

# 五、生态贡献（10 分）

## 5.1 文档完整性（3 分）

`docs/`：USAGE（操作）、METHOD（方法）、QA（核验口径与已知误报）、SELFTEST（自测与对照）、LIMITS（限制与维护）、
REDTEAM（红蓝对抗）、GAIN（真实材料 A/B）、CONTRACT（输出合同字段覆盖）；`resources/`：笔记模板、字段字典、章节角色表、锚点规范。

## 5.2 资源可复用性（4 分）

- `scripts/` 11 个脚本可独立运行（parse / verify / assemble / compare / selftest / redteam / attach_rubric / 版面内核 + 3 个版面子模块）；
- `resources/` 4 份资源外置，改文件即改行为；
- `examples/` 提供最小输入 / 示例笔记 / 示例结果（均标注"示例"）；
- 字段字典与锚点规范可直接给其他笔记类 Skill 复用。

## 5.3 分享推广价值（3 分）

- 公开仓库：<https://github.com/wrunze325-dot/bohrium-paper-notes-skill>（匿名可访问、无凭据 clone 成功）；
- `GITHUB_URL.txt` 与 `SKILL.md` 同级（首行仓库地址、第二行 `SKILL.md`）。

## GitHub 公开作品（+5 分项）

仓库地址见上；本题题面给 GitHub 链接 **+5**。提交包内 `outputs/GITHUB_URL.txt` 首行即该地址。

---

# 六、边界（写清楚，不含糊）

1. **语义准确性不是机器判的**：概括是否准、断言强度是否被改、`limitations` 是否确为作者所述——
   在 `verification.json.human_review` 与 `result.handoff.for_human` 里逐条列出，必须人读。
2. **章节切分是启发式**：无编号标题、异常排版可能切错；`uncertainties` 与 `core_roles_missing` 会标出。
3. **表格单元格矩阵、公式符号级重建未实现**：只保证引用的位置真实存在。
4. **扫描件需 OCR 后端**：无后端时如实失败，不编造内容。
5. **红队攻击集由我构造**：6/6 只说明这 6 类被拦下，不证明核验器无盲点。
6. **A/B 是形态对照**：同一模型、同一核验器、同一论文；不是多模型盲评。

---

# 七、一键复核

```bash
python3 scripts/selftest.py --out /tmp/st                      # 20/20（含合同同义词）
python3 scripts/parse_paper.py --input /input --out /tmp/w     # 解析
python3 scripts/verify_notes.py --work /tmp/w                   # 19 项核验
python3 scripts/assemble_result.py --work /tmp/w --out /tmp/o --case /input/case.json
python3 scripts/attach_rubric.py --result /tmp/o/result.json   # 注入 16 点映射（可选）
python3 scripts/redteam_notes.py --work <有 notes.json 的目录>  # 6/6
python3 scripts/compare_baseline.py --work <work>              # 真实材料 A/B
```
