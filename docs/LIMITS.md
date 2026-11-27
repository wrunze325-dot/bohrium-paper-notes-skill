# 限制与适用范围（LIMITS）

## 1. 依赖与版本

| 依赖 | 版本 | 必需 | 说明 |
|---|---|---|---|
| Python | ≥3.9（自测环境 3.11.9） | 是 | 只用标准库 + 一个 PDF 后端 |
| pymupdf | ≥1.23（自测 2.2 / 1.24 亦可） | 三选一 | 首选：有字号/字体/bbox，分栏与上下标最准 |
| pdfplumber | ≥0.10 | 三选一 | 次选：words 级几何，字号信息较弱 |
| pypdf | ≥3.0 | 三选一 | 兜底：只有文本，几何为合成值，会标注降级 |
| tesseract 或 pymupdf-ocr | 任意 | 否 | 扫描件 OCR；没有时如实报 `ocr_unavailable` |

- 无网络依赖、无外部服务、无模型 API 调用（模型由调用方 Agent 提供）。
- 无字体/Office 依赖：输出为 UTF-8 文本与 JSON，不生成 docx/pptx，因此不需要渲染预览。

## 2. 输入范围

**支持**：单篇论文的 PDF（单栏/双栏、跨页、含图表公式）、markdown、txt、html、docx（纯文本层）、
latex 源码（`--text` 指定）。一题多材料时只解析主文档并在 uncertainties 说明。

**不支持/不保证**：

- 纯扫描件且无 OCR 后端 → 失败并报告，不编造；
- 加密 PDF → 需无密码版本；
- 三栏以上、竖排（中文古籍/日文竖排）、手写稿 → 版面内核未专门适配，可能错序，会在 uncertainties 提示；
- 表格单元格结构：只抽图注与引用段，**不重建单元格矩阵**；
- 公式符号级重建：只给公式块锚点与编号，不保证逐符号正确；
- 图表图像内容：不读图（无多模态），只读图注与引用图表的正文；
- 多篇论文的跨文献综述：本 Skill 单篇产出，跨篇比较靠 `paper_card.json` 固定字段并排；
- 论文结论的正确性判断：只记录作者报告了什么。

## 3. 输出范围

- 主结果 `result.json`：合同字段 + 全量笔记块 + 证据索引 + 状态 + 不确定性 + 变更记录。
- 工件：`result.md`/`notes.md`、`paper_card.json`、`knowledge_points.jsonl`、`anchors.csv`、
  `verification.json`、`verify_report.md`、`digest.md`、`full.md`、`artifacts_manifest.json`。
- 不产出图片、不改原 PDF、不写回 `/input`。

## 4. 质量边界

1. **语义准确性由人判断**。核验器证明的是可核验性（锚点在、引文原文、数字有出处），
   不是"概括对"。`verification.human_review` 列了必须人工确认的 5 项。
2. **章节切分是启发式**。无编号标题、异常排版可能错切；`core_roles_missing` 与 uncertainties 会提示。
   错切时按实际解析出的 sections 写笔记，不要硬套标准章节名。
3. **数字核验有归一化**（万/亿/million/M、上标指数），极端写法（如 `1.2×10³` 抽成 `1.2 10 3`）可能误报，
   见 docs/QA.md 的已知误报。
4. **引文 loose 匹配会放宽**（去非字母数字），短引文可能误命中；要求 quote ≥12 字符以降低风险。

## 5. 时间与预算

- 解析：20 页内约 1-3 秒；60 页约 5-8 秒（取决于后端）。
- 核验/组装：<1 秒。
- 模型侧：按评测预算（64 次请求 / 900 秒）设计，单篇正常 4-9 次请求（见 docs/USAGE.md 第 4 节）。
- 超长文（>40 页）：digest 按字符预算截断，先写核心四节并标 partial。

## 6. 维护信息

| 项 | 值 |
|---|---|
| 版本 | 1.1.0（v1.1：result.json 增加 next_actions / handoff） |
| 入口 | `scripts/parse_paper.py` → `notes.json` → `scripts/verify_notes.py` → `scripts/assemble_result.py` |
| 回归测试 | `python3 scripts/selftest.py --out /tmp/selftest`（15 项，含 8 类缺陷注入 + 交接字段断言） |
| 已知未修 | 三栏/竖排版式；表格单元格矩阵；公式符号级重建；图表图像内容理解 |
| 升级建议 | 新增 PDF 后端时改 `pdf_outline.extract_document`；新增合同字段时改 `assemble_result.FIELD_MAP`；
新增核验项时在 `verify_notes.run()` 追加 `Check(...)` 并同步 docs/QA.md |
| 数据与隐私 | 不联网、不上传；笔记与解析产物只落本地 `/app/work`、`/app/output` |

## 7. 与评测的关系

赛题固定案例由评测平台用自己的论文运行本 Skill。本仓库中的自测（合成论文 + 公开论文）
**不是**案例结果，不能外推为得分；`docs/SELFTEST.md` 里的对照是"笔记形态对照"，
不是"基础 Agent vs Skill Agent"的模型对照实验。
