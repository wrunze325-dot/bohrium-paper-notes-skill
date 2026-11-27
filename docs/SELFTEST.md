# 自测与对照结果（SELFTEST）

**所有数字都来自自测样本与公开论文，不是赛题固定案例的结果。**
赛题案例由评测平台用自己的论文运行，本文件不冒充案例成绩。

复现命令：

```bash
python3 scripts/selftest.py --out /tmp/selftest        # 合成论文全链路 + 缺陷注入
python3 scripts/parse_paper.py --input /input --out /tmp/work
python3 scripts/verify_notes.py --work /tmp/work
python3 scripts/assemble_result.py --work /tmp/work --out /tmp/out
```

环境：Windows 10 / Python 3.11.9 / pymupdf 2.2 / 无 GPU / 无网络依赖。

---

## 1. 确定性自测：15/15 通过（含 8 类缺陷注入 + 交接字段断言）

`scripts/selftest.py` 用一篇合成的 7 节小论文（`--out` 目录下自动生成）跑
parse → notes → verify → assemble，然后往合规笔记里逐个注入缺陷，要求核验器**必须报错**：

| 用例 | 注入的缺陷 | 期望被抓的检查 | 结果 |
|---|---|---|---|
| parse_runs | —（正常解析） | 解析出 ≥6 节 | 通过（7 节 / 7 段） |
| good_notes_pass | —（合规笔记） | verification=pass | 通过 |
| assemble_contract | — | 5/5 合同字段落位 | 通过 |
| result_has_case_id | — | case_id 原样保留 | 通过 |
| D1_anchor_not_exist | 锚点改成不存在的 `p999` | V05 | 抓到（fail） |
| D2_quote_fabricated | quote 换成论文里没有的句子 | V06 | 抓到（fail） |
| D3_number_wrong | `numbers` 里塞原文没有的 987654.3 | V07 | 抓到（partial） |
| D4_section_missing | 删掉一条章节笔记 | V03 | 抓到（fail） |
| D5_duplicate_term | 重复一个知识点（同 term 不同 id） | V09 | 抓到（partial） |
| D6_claim_without_anchor | 加一条无锚点 claim | V11 | 抓到（fail） |
| D7_card_reported_no_anchor | 卡片字段 reported 但清空 anchors | V08 | 抓到 |
| D8_status_dishonest | 只留 2 节笔记却标 success | V12 | 抓到（fail） |
| honest_failure_without_notes | 删掉 notes.json 后组装 | status=failed、无编造内容 | 通过 |
| result_has_handoff | —（v1.1 交接字段） | `next_actions` 非空、`handoff.status=complete`、有 `next_agent_hint`/`for_human` | 通过 |
| handoff_blocked_when_no_notes | 无笔记时组装 | `handoff.status=blocked` + 可执行清单 + `takeover.files` | 通过 |

机器可读结果：`tests/selftest_report.json`（`passed=15, total=15, ok=true`）。

---

## 2. 公开论文冒烟：arXiv 1706.03762（Attention Is All You Need）

单栏 15 页，含 5 图 / 4 表 / 23 个公式块 / 40 条参考文献。

| 阶段 | 结果 | 耗时 |
|---|---|---|
| 解析 | 24 节 / 316 段落单元 / 5 图 / 4 表 / 23 公式 / 40 参考文献 | 0.84 s |
| 笔记 | 22 条章节笔记（核心角色覆盖 1.0）、38 条 claim、16 个知识点 | 模型侧 ~3 轮 |
| 核验 | **pass**：锚点 53/53（1.0）、引文 67/67 exact（1.0）、数字 107 个全部可回溯（1.0）、卡片 7/7、章节覆盖 1.0、无重复 term | <0.2 s |
| 组装 | 5/5 合同字段 satisfied；11 个产物（result.json 约 120 KB） | <0.2 s |

核验关键指标（`verification.json.metrics`）：

```
V03.all_coverage=1.0  V03.core_coverage=1.0
V05.anchors_total=53   V05.resolve_rate=1.0
V06.quotes=67  V06.exact=67  V06.fidelity_rate=1.0
V07.numbers=107 V07.missing=0 V07.fidelity_rate=1.0
V08.completeness=1.0 (7/7)   V09.unique_terms=16  V09.dup_terms=0
V11.claims_without_anchor=0  V12.all_coverage=1.0 V12.anchor_resolution=1.0
```

值得记录的**真实不确定性**（笔记里如实写了，不是补齐成"完美"）：

- 英法 BLEU 在摘要写 41.8、6.1 节写 41.0，两处口径不一致 → 分别按出处记录，标为 `conflict`，不合并；
- 公式块被 PDF 拆成 p059/p060/p061 → 用 `e1` + 页码锚定，不逐符号重建；
- `limitations` 无单列章节 → 卡片写 `not_reported` + why + checked_anchors，不替作者编局限。

---

## 3. 版式鲁棒性：arXiv 1512.03385（Deep Residual Learning，双栏 12 页）

| 项 | 结果 |
|---|---|
| 解析 | 13 节 / 763 段落单元 / 10 图 / 14 表 / 28 公式 / 38 参考文献，2.18 s |
| 双栏处理 | `layout.columns=2`，按栏带排序；跨栏断段已合并（笔记里可看到 p14x 段 `page_end` > `page`） |
| 角色识别 | `3. Deep Residual Learning` → method，`4. Experiments` → result，子章节正确继承 |
| 诚实边界 | 该论文**没有 Conclusion 章节**，`core_roles_missing=["conclusion"]` 如实报告，未硬凑 |

---

## 4. 异常路径（负向测试）

| 构造 | 现象 | 是否符合预期 |
|---|---|---|
| 扫描页（无文字层，图像 PDF） | `status=failed`，`paragraphs=0`，uncertainties 含 `kernel:no_text_layer`、`kernel:ocr_unavailable`、`kernel:unreadable_page`，`next_actions` 给出 OCR 建议 | ✅ 如实失败，不编内容 |
| 加密 PDF（AES-256） | `status=failed`，uncertainties 含 `encrypted_pdf`，backend=none | ✅ 如实失败，不猜正文 |
| 缺 notes.json 直接组装 | 输出 `result.json`（status=failed + 原因 + 解析层不确定性），`section_notes=[]` | ✅ 失败也有可复核产物 |
| 合同字段不认识 | 字段下写 `{_unmapped:true, why:...}`，`contract_mapping.satisfied=false` 并说明 | ✅ 不静默留空 |

---

## 5. 形态对照：模板摘要 vs 锚点笔记（同一论文、同一核验器）

`scripts/compare_baseline.py` 在同一份 `paper.json` 上生成"通用摘要模板"形态的笔记
（通篇摘要 + 背景/方法/结果/结论四段、无段落锚点、无原文引文），与 Skill 要求的锚点笔记
用**同一个核验器**比较：

| 指标 | baseline（模板摘要形态） | skill（锚点笔记形态） |
|---|---|---|
| verification.status | fail | **pass** |
| 章节覆盖率 V03 | 0.0455（1/22 节） | **1.0** |
| 锚点解析率 V05 | 0.0 | **1.0** |
| 引文保真率 V06 | 0.0（无引文） | **1.0**（67/67） |
| 卡片完整度 V08 | 0.2857（2/7） | **1.0**（7/7） |
| 无锚点 claim 数 V11 | 1 | **0** |
| blocking 失败 | V03, V08, V11 | **无** |

**口径声明**：这里对照的是**笔记形态**（模板摘要 vs 锚点笔记），不是"基础 Agent vs Skill Agent"
的模型对照实验。后者需要同论文、同预算、分别运行两个 Agent，由评测平台执行；
本 Skill 不自造模型成绩，只提供可复现、可独立核验的形态差异证据。

`V07` 在 baseline 侧为 1.0 是"空集通过"（模板里没有带数字的论断），不构成优势，已在此说明。

---

## 6. 自测的局限

1. 合成论文只覆盖 7 节的小样本，证明的是"链路与核验逻辑"，不是"真实版式覆盖率"；
2. 公开论文（Attention / ResNet）是自测样本，**不是赛题案例**，不能外推为案例得分；
3. 笔记内容由模型撰写，核验器只能证明"锚点/引文/数字可回溯"，不能证明"概括准确"；
4. 双栏测试只覆盖 2 篇，未覆盖三栏、竖排、数学密集（如纯定理证明）等极端版式。
