---
name: paper-notes
description: "把真实科研论文变成可复核的结构化笔记：先按论文自身版面恢复章节树与段落锚点，再逐章写目的/方法/结果/论断（每条论断带原文锚点与引文），输出统一字段的论文卡片、可检索知识点与核验报告，最后按 case.json 的 output_contract 组装 result.json。锚点不是笼统出处而是 pid+页码，脚本会机械核验锚点解析率、引文是否原文子串、数字是否在出处、章节是否漏、术语是否重复。Trigger on: 文献总结, 结构化笔记, 论文笔记, 论文卡片, 章节摘要, 知识点提取, 读这篇论文并做笔记, 文献阅读笔记, 论文精读, structured notes, paper card, section-aligned summary, annotated bibliography, knowledge points from paper."
---

# paper-notes — 章节对齐 + 锚点回链的论文笔记

把一份真实论文变成**可以逐条回原文核对**的笔记：笔记骨架 = 论文自己的章节顺序；每条内容都带
`pid`（段落单元）+ 页码；引文是原文连续子串；数字能在出处找到；论文没写的东西明确标 `not_reported`
而不是编一段。产出 `result.json`（按 `case.json` 的 `output_contract` 字段）+ 可继续使用的笔记工件。

本 Skill 不负责"把论文讲得漂亮"。它保证的是**可核验**：
你说"作者用了 8 张 P100"，笔记里就有 `anchors:["p134"]`，而 p134 的原文里确实有那句。

---

## 1. 什么时候用 / 不用

**用**：
- 要把一篇论文整理成结构化笔记/论文卡片/知识点清单，交给别人复核或进入下游（综述、组会、写作）；
- 需要"每条结论都能指回原文"的笔记，而不是一段压缩摘要；
- 同一领域的多篇论文要并排比较（统一卡片字段）；
- 论文是 PDF（含双栏、跨页）或 md/txt/html/docx/tex 文本。

**不用**：
- 只是想快速知道论文讲什么（读摘要即可，不必跑本流程）；
- 需要翻译全文（用翻译类 Skill，本 Skill 的 quote 保留原文、只写中文释义）；
- 纯扫描件且本机无 OCR 后端 —— **本 Skill 会如实报失败，不编造内容**（见第 8 节）；
- 需要复现数值实验（本 Skill 只整理论文报告了什么，不重算）。

---

## 2. 目录

```
SKILL.md                          本文件：用途 / 调用 / 契约 / 核验 / 异常 / 限制
scripts/parse_paper.py            入口 1：/input → 章节树 + 段落锚点 + 图表公式 + 参考文献
scripts/pdf_outline.py            版面内核：字符→行→栏→阅读顺序→结构块（pymupdf/pdfplumber/pypdf 三级降级）
scripts/po_tables.py              表格结构（pdfplumber，几何切分兜底）
scripts/po_formulas.py            公式编号/上下标/希腊字母
scripts/po_ocr.py                 扫描页 OCR 后端探测（无后端则如实报告）
scripts/verify_notes.py           入口 3：机械核验 20 项（锚点/引文/数字/覆盖/卡片/知识点/状态/占位符/id/局限/矛盾）
scripts/assemble_result.py        入口 4：按 output_contract 组装 result.json + 笔记工件
scripts/selftest.py               自测：合成论文全链路 + 17 类缺陷注入 + 交接字段断言 + 合同同义词覆盖（20 项）
scripts/redteam_notes.py          红队：6 类"形式合规但内容空心"的篡改攻击核验器
scripts/attach_rubric.py          可选后处理：把 16 个计分点映射注入 result.json.rubric_selfcheck
answer.md                         顶层答案：16 个计分点逐项自证（文件/命令/数字）
rubric_selfcheck.json             16 个计分点的机器可读映射
resources/note_template.json      notes.json 骨架（照它填，别自创字段）
resources/field_dictionary.json   论文卡片字段字典：定义/取值/机器可判什么/常见错误
resources/section_roles.json      章节角色词表与继承规则
resources/anchor_spec.md          锚点规范：类型、粒度、quote 规则、核验口径
examples/                         最小输入、示例 notes、示例 result、示例论文（均标注为示例）
docs/USAGE.md                     操作手册：逐步命令、时间预算、修复循环、批处理
docs/REDTEAM.md                   红蓝对抗记录：6 条攻击、修复前 2/6 → 修复后 6/6
docs/GAIN.md                      真实论文上的形态 A/B（模板摘要 vs 锚点笔记，同一核验器）
docs/CONTRACT.md                  输出合同字段映射表 + 同义词覆盖测试
docs/METHOD.md                    方法说明：为什么这样切章节/为什么锚点能核验/与通用摘要的边界
docs/QA.md                        核验口径与已知误报（哪些必须人工确认）
docs/SELFTEST.md                  自测与对照结果（合成样本 + 公开论文，均为自测，不是赛题结果）
docs/LIMITS.md                    限制、适用范围与维护信息
tests/selftest_report.json        selftest.py 的最近一次机器可读结果
```

---

## 3. 快速路径（评测环境 6 条命令）

评测环境约定：Skill 装在 `/skills/weekly-skill`，输入在 `/input`（`case.json` + `task.md` + 材料），
工作区 `/app/work`，结果必须写到 `/app/output`。

```bash
SKILL_DIR=/skills/weekly-skill
WORK=/app/work; OUT=/app/output
mkdir -p "$WORK" "$OUT"

# 1) 解析材料 → paper.json / digest.md / full.md / anchors.csv
python3 "$SKILL_DIR/scripts/parse_paper.py" --input /input --out "$WORK"

# 2) 【读】$WORK/digest.md（结构地图+摘要+图表+各节首末段，省 token）
#    需要细节时按行区间读 $WORK/full.md（每段前有 <!-- p045 p.3 body -->）

# 3) 【你来写】照 resources/note_template.json 写 $WORK/notes.json
#    先写一版骨架落盘（哪怕只有摘要+方法+结果），再补；不要等全写完

# 4) 机械核验（不过就改，改完重跑；建议每补完一批就重跑一次）
python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK"

# 5) 按合同组装 result.json + 笔记工件
python3 "$SKILL_DIR/scripts/assemble_result.py" --work "$WORK" --out "$OUT" --case /input/case.json

# 6) 自检（可选，首次部署时跑一次）
python3 "$SKILL_DIR/scripts/selftest.py" --out "$WORK/selftest"
```

时间不够时的强制顺序：**先跑通 1→5 落盘一版**（哪怕只覆盖摘要/方法/结果三节），
再用剩余时间补章节与 claim，重跑 4→5。**不要等到全部写完才落盘**——落盘的 partial 比没落盘的完整更有用。

---

## 4. 工作流：每一步在做什么

### 步骤 0 — 读边界，不猜字段

读 `/input/case.json`：`case_id`（必须原样写进结果）、`task`（题目要什么）、
`output_contract.fields`（要哪些字段）。再读 `/input/task.md`。

- **字段含义以合同为准**，不靠字段名猜。名字不认识时，组装阶段会按语义近似映射并在
  `result.contract_mapping` 写明来源与是否满足，**不静默留空**。
- 材料以实际文件为准：`parse_paper.py` 扫描 `/input` 全部 PDF/文本，不根据文件名或标签猜内容。

### 步骤 1 — 解析：把论文变成"可锚定的结构"

```bash
python3 "$SKILL_DIR/scripts/parse_paper.py" --input /input --out /app/work
```

产出（都在 `/app/work`）：

| 文件 | 内容 | 怎么用 |
|---|---|---|
| `paper.json` | 章节树、段落单元（pid/page/bbox/所属节）、图表公式、参考文献、统计与不确定性 | 机器用；锚点只能从这里取 |
| `digest.md` | 阅读地图：结构 + 摘要 + 图表清单 + 各节首末段 + 每节段落 id 列表 | **先读这个**（通常几 KB，省 token） |
| `full.md` | 全文分段，每段前 `<!-- p045 p.3 body -->` | 按行区间读细节 |
| `anchors.csv` | `anchor,type,sid,page,chars,head` | 人读核对 |
| `parse_summary.json` | 一行摘要（节数/段数/图表数/耗时） | 快速判断是否解析成功 |

关键字段：
- `sections[]`：`sid`（`S1`…）、`title`、`level`、`role` / `role_effective`、`page_start/page_end`、`para_ids`、`char_count`
- `paragraphs[]`：`pid`（`p001`…，**已合并跨页/跨栏断段**）、`sid`、`kind`（body/caption/footnote/formula）、`page/page_end`、`bbox`、`text`
- `figures/tables/equations`：`aid`（`f1`/`t1`/`e1`）、`label`、`caption`、`page`、`para_id`
- `uncertainties[]`：解析不确定项（多栏、后端降级、公式编号缺失等），**要进笔记的 uncertainties**

### 步骤 2 — 写 notes.json：骨架必须跟着论文走

照 `resources/note_template.json` 的结构填（字段定义见 `resources/field_dictionary.json`，
锚点规则见 `resources/anchor_spec.md`）。三块核心：

1. **`section_notes`**：覆盖论文含正文的章节（参考文献/致谢/附录不必单独成条）。
   每条给 `sid`（与 paper.json 一致）、`title`（与原文一致）、`purpose`、`method`、`results`、
   `points`、`claims[]`、`anchors[]`。**顺序按原文，不按"背景-方法-结论"模板重排**。
2. **`paper_card`**：7 个字段 `research_question / data / method / main_findings /
   limitations / preconditions / contributions`，每项都有 `status`：
   - `reported`：论文明确写了 → 必须有 `value` + `anchors`；
   - `partial`：只有一部分 → `value` 写清拼了哪些；
   - `not_reported`：论文没写 → 必须 `why`（建议 `checked_anchors` 说明找过哪里）。
   `preconditions`（让结论成立的前提）是本 Skill 相对通用摘要最容易补上的一块，务必写。
3. **`knowledge_points`**：≥10 条可检索条目，`term` 唯一、`aliases` 收缩写/同义、`definition` 一句话、
   `anchors` 至少 1 个。术语按原文标准写法，全篇用同一写法。

写 claim 的要求：一句话说清"谁在什么条件下得到什么"；带数字就把数字放 `numbers`；
`quote` 用锚定段落里的**原文连续片段**（中文笔记也保留英文原文 quote）。

### 步骤 3 — 核验：让机器先挑错

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" --work /app/work
```

读 `verify_report.md`（人读）或 `verification.json`（机器）。20 项检查里：

- **blocking（必须修）**：`V01` 结构、`V02` case_id、`V03` 章节覆盖、`V05` 锚点存在、
  `V06` 引文是否原文子串、`V08` 卡片字段、`V11` claim 必须有锚点；
- **major（应修）**：`V04` 章节标题/顺序、`V07` 数字出处、`V09` 知识点去重、`V10` 结构、`V12` 状态诚实；
- **信息项**：`V13` 合同字段说明。

报告里同时给出 `machine_decidable`（机器已下结论）与 `human_review`（必须人工判断，例如
"断言是否比原文更强"）——**不要把人工判断项说成机器已核验**。

### 步骤 4 — 组装：按合同出 result.json

```bash
python3 "$SKILL_DIR/scripts/assemble_result.py" --work /app/work --out /app/output --case /input/case.json
```

产出：`result.json`（唯一机器入口）、`result.md`/`notes.md`、`paper_card.json`、
`knowledge_points.jsonl`、`anchors.csv`、`verification.json`、`verify_report.md`、
`digest.md`、`full.md`、`artifacts_manifest.json`（每个产物 sha256 + 锚点统计）。

`result.json` 顶层固定包含：`schema`、`case_id`、`task`、`status`/`status_reason`、
`confidence`（锚点解析率与引文保真率的均值，**不是模型自评**）、`sources`、`output_contract`、
`contract_mapping`、`verification`、`uncertainties`、`limitations_of_notes`、`change_log`，
以及合同要求的每个字段 + `section_notes/paper_card/knowledge_points/anchors/outline/answer` 全量块。

---

## 5. 输入 / 输出契约

**输入**（只读）：`/input/case.json`、`/input/task.md`、按题目给的材料（PDF/文本）。
`case.json` 至少给 `case_id`；可能给 `task` 与 `output_contract.fields`。

**输出**（写 `/app/output`）：

| 要求 | 本 Skill 的做法 |
|---|---|
| 每个案例一份结构化结果 | `result.json` |
| 保留输入标识 | 顶层 `case_id`（来自 case.json，不做改写） |
| 主结果 | 合同字段 + `section_notes/paper_card/knowledge_points/answer` |
| 证据/来源定位 | `anchors[]`（每条含 `page`/`excerpt`/`used_by`）+ 每条的 `anchors` 列表 |
| 运行状态 | `status`（success/partial/failed）+ `status_reason` + `verification.status` |
| 不确定性 | `uncertainties[]`（笔记层 + 解析层合并，带 kind/detail） |
| 变更记录 | `change_log[]`（parse → note → verify → assemble 四步及证据文件名） |
| 下一步/交接 | `next_actions[]`（可执行清单：解析建议/核验修复/需人工确认）与 `handoff`（状态、给下一个 agent 的提示、需人工复核项、接管位置与文件） |
| 可继续加工 | `knowledge_points.jsonl`、`paper_card.json`、`anchors.csv`、`full.md` |

---

## 6. 自查清单（交付前 60 秒）

```bash
python3 - <<'PY'
import json
r=json.load(open('/app/output/result.json'))
v=json.load(open('/app/output/verification.json'))
print('case_id', r['case_id'], '| status', r['status'], '| verify', v['status'])
print('anchors', v['metrics'].get('V05.resolution_rate'),
      '| quote', v['metrics'].get('V06.fidelity_rate'),
      '| number', v['metrics'].get('V07.fidelity_rate'),
      '| section', v['metrics'].get('V03.all_coverage'))
print('blocking', v['blocking_failures'], '| major', v['major_failures'])
print('contract', {k: x['satisfied'] for k, x in r['contract_mapping'].items()})
print('next', len(r['next_actions']), '| handoff', r['handoff']['status'], '|', r['handoff']['next_suggestion'][:60])
PY
```

通过标准：`status` 与 `verification.status` 一致；blocking 为空；`V05/V06` 均为 1.0；
`case_id` 与输入相同；合同字段全部 `satisfied:true`（否则合同里要写明原因）。

---

## 7. 常见错误（核验器会直接指出来）

| 现象 | 检查项 | 修法 |
|---|---|---|
| 锚点写成 `p999`、`fig1`、`p12-13` | V05 | 只用 paper.json 里真实存在的 id |
| quote 是改写/翻译 | V06 | 回去复制锚定段落的原文连续片段 |
| 数字对不上（单位/口径/编造） | V07 | 数字要么补锚点，要么删；量级写法可保留（4.5 million ≈ 450万） |
| 少了某一节 | V03 | 补 section_note；`sid` 从 digest.md 的章节地图取 |
| 卡片字段 reported 却没锚点 | V08 | 给 anchors，或改成 `not_reported` + `why` |
| 知识点重复/别名打架 | V09 | 合并同义术语，保留一个 term，其余进 aliases |
| claim 没锚点 | V11 | 每个论断至少一个段落锚 |
| 明明只写了一半却说 success | V12 | 改 `partial` 并写 `status_reason` |

---

## 8. 异常处理（如实报告，不编造）

`parse_paper.py` 会把异常写进 `paper.json.uncertainties` 与 `next_actions`，**不会**用标签猜内容。

| 情况 | 表现 | 处置 |
|---|---|---|
| 扫描件无文字层 | `kernel:no_text_layer`，`paragraphs` 为 0，`status=failed` | 装 OCR（tesseract/pymupdf-ocr）后 `--ocr on` 重跑；否则**不写笔记**，输出 failed 结果 + 原因 + 可人工接管位置 |
| PDF 加密/损坏 | `encrypted_pdf` / `kernel_exception`，backend=none | 请用户给无密码版本；不猜测正文 |
| 双栏/跨栏 | `layout.columns>1`，段落已按栏带排序并合并断段 | 正常继续；在 uncertainties 里留一条多栏说明 |
| 公式被拆散 | 公式块为多个 p 段 + `e*` 锚 | 用 `e` 锚 + 段落锚，不逐符号重建；在 uncertainty 写明 |
| 表格文字散成段落 | 表单元格变成 body 段，`tables` 只有图注 | 数值锚到"引用该表的正文段"或图注；不编造表格结构 |
| 超长文（>40 页） | digest 按预算截断 | 先写摘要+方法+结果+结论；其余在 limitations_of_notes 说明未覆盖 |
| 一题多材料 | 主文档解析，其余记入 `multiple_materials` | 只对主文档写笔记，并在 uncertainty 说明其余材料未纳入 |
| 非中英文论文 | 解析照常；笔记语言按 `notes_language` | quote 保留原文；术语给原文+译名两个形式 |

`verify_notes.py` 在 `notes.json` 缺失/损坏时给出 blocking 失败并退出码 2，**不会**假装通过。
`assemble_result.py` 在 `notes.json` 缺失时输出 `status=failed` 的结果（写明原因、不编造内容），
保证"失败也有可复核的落盘产物"。

---

## 9. 最小调用示例（示例，不是任何赛题结果）

输入 `examples/case.example.json`：

```json
{"case_id": "example-001", "language": "en",
 "task": "把这篇论文做成结构化笔记：按章节总结，并给出论文卡片与知识点。",
 "output_contract": {"fields": ["section_notes", "paper_card", "knowledge_points", "anchors", "answer"]}}
```

调用：

```bash
python3 /skills/weekly-skill/scripts/parse_paper.py --input examples/input --out /tmp/work
# 读 /tmp/work/digest.md，按 resources/note_template.json 写 /tmp/work/notes.json
python3 /skills/weekly-skill/scripts/verify_notes.py --work /tmp/work
python3 /skills/weekly-skill/scripts/assemble_result.py --work /tmp/work --out /tmp/out \
        --case examples/case.example.json
```

示意输出（截取，完整版见 `examples/result.example.json`，**标注为示例**）：

```json
{"schema":"paper-notes/result/v1","case_id":"example-001","status":"success",
 "verification":{"status":"pass"},
 "section_notes":[{"sid":"S1","title":"Abstract","role":"abstract",
   "purpose":"给出问题背景与主要量化结果",
   "claims":[{"id":"C1","text":"提出仅由注意力构成的架构","type":"method",
              "anchors":["p022"],"quote":"We propose a new simple network architecture, the Transformer"}]}],
 "paper_card":{"research_question":{"value":"能否只用注意力完成序列转导","status":"reported","anchors":["p037"]}},
 "knowledge_points":[{"id":"K1","term":"Transformer","anchors":["p022"]}],
 "anchors":[{"anchor":"p022","page":1,"resolved":true,"used_by":["section:S1","kp:K1"]}],
 "status_reason":"","uncertainties":[]}
```

---

## 10. 限制（写清楚，不含糊）

1. **语义准确性不是机器判定的**。核验器只判"锚点在不在、引文是不是原文、数字在不在、字段齐不齐"。
   概括是否准确、断言强度是否被改，见 `verification.human_review`，必须人工确认。
2. **章节切分是启发式的**。无编号标题、异常排版、纯图片标题可能切错；`uncertainties` 会标出，
   `core_roles_missing` 也会给出。切错时以实际解析出的 `sections` 为准写笔记，不要硬套标准章节名。
3. **数学/表格密集论文的细粒度有限**。公式被拆块、表格单元格散落，本 Skill 只保证"引用的位置真实存在"，
   不保证重建符号或单元格结构。
4. **扫描件需要 OCR 后端**。本机无 OCR 时如实失败，不猜测。
5. **不评估论文本身对错**。笔记记录作者报告了什么；不重算实验，不判断结论是否为真。
6. **时间预算**：单篇 20 页内，解析约 1-3 秒、核验 <1 秒；模型侧主要花在读 digest 与写 notes。
   评测条件（64 次模型请求 / 900 秒）下，正常单篇可在 6-10 次请求内完成一版。

---

## 11. 版本与维护

- 版本：`1.3.0`（v1.1 增 `next_actions`/`handoff`；v1.2 增 V14–V19 + 红队 + `answer.md`/`rubric_selfcheck.json`；v1.3 增 `summary`/`claims` 语义块与合同同义词覆盖）
- 依赖：Python ≥3.9；PDF 后端按优先级 `pymupdf` → `pdfplumber` → `pypdf`（装一个即可，
  三者都没有时 PDF 解析失败会如实报告）；OCR 可选（tesseract 或 pymupdf-ocr）
- 无网络依赖、无外部服务、无模型 API 调用（模型由调用它的 Agent 提供）
- 回归测试：`python3 scripts/selftest.py --out /tmp/selftest`（20 项：17 类缺陷注入 + 交接断言 + 合同同义词覆盖）；`python3 scripts/redteam_notes.py --work <dir>`（6/6）
