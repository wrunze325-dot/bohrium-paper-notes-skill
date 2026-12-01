# 输出合同（output_contract）覆盖说明

> 为什么单独写这个文件：平台固定案例的 `case.json` 由组织方给，**字段名不一定与我们的默认写法相同**。
> 组装脚本必须把「案例要求什么」映射到「笔记里已有什么」；映射不上时写明原因，而不是留空。
> 本文档记录映射表、覆盖测试与已知边界。对应实现：`scripts/assemble_result.py` 的 `FIELD_MAP`。

---

## 1. 映射机制

1. `assemble_result.py` 读 `case.json.output_contract.fields`（字符串数组或 `{name,...}` 数组）；
2. 对每个字段名归一（小写、`-`→`_`）后按正则表匹配到一个**语义块**；
3. 命中则把该块内容写进 `result.json[字段名]`，并在 `contract_mapping[字段名]` 里写
   `{source, meaning, satisfied: true, evidence}`；
4. 未命中不静默留空：该字段写 `{_unmapped: true, why: ...}`，并在 `contract_mapping` 里说明
   「无法确定对应关系 + 完整笔记见 section_notes/paper_card/knowledge_points/answer」。

## 2. 已覆盖的字段名（同义词表）

| 语义块 | 覆盖的字段名（正则） |
|---|---|
| `section_notes` | section_notes / sections / chapter_notes / notes / structured_notes / summary_by_section / section_summaries / chapter_summaries / per_section_summary / notes_by_section |
| `paper_card` | paper_card / card / paper_summary_card / metadata / facts / paper_profile / profile / card_fields / paper_metadata |
| `knowledge_points` | knowledge_points / knowledge / kps / concepts / terms / concept_list / key_points / knowledge_items / concepts_list / terms_list / entities / glossary / key_concepts |
| `anchors` | anchors / evidence / sources / citations / source_links / provenance / locators / evidence_links / quotes / source_map / grounding / citations_map |
| `answer` | answer / final_answer / response / output / content / notes_md / note / result_text / markdown / report / notes_text |
| `summary` | summary / short_summary / executive_summary / abstract / overview |
| `claims` | claim / claims / claim_list / assertions |
| `verification` | verification / verify / self_check / checks / validation / audit |
| `status` | status / run_status / outcome |
| `uncertainties` | uncertainty / uncertainties / limits / caveats / unknowns / open_questions / not_reported |
| `limitations_of_notes` | limitations / limits_of_notes / weaknesses / risks |
| `outline` | outline / structure / toc / section_map / sections_outline / chapter_map / section_outline / structure_map / section_structure |
| `display_items` | figures / tables / equations / captions / display_items / figures_tables / tables_figures / assets |
| `references` | references / bibliography / bib / refs / bibliography_list |
| `handoff` | handoff / next_steps / follow_up / next_actions |
| `change_log` | change_log / changelog / revision_notes / revisions / history |
| `case_id` | case_id / id / input_id / task_id |

`summary` 与 `claims` 是本版新增的两个语义块：

- `summary` = 一句话结论 + 标题 + 主要发现 + 各章节目的清单（给"要一段概要"的合同）；
- `claims` = 把各章节的 claim 拉平成一张表（含 `section`/`anchors`/`quote`），给"要论断清单"的合同。

## 3. 覆盖测试（可复跑）

`selftest.py` 里有一条 `contract_synonyms_covered`：用 11 个**非常见**字段名
（`summary / claims / section_summaries / glossary / evidence_links / key_points /
outline / figures_tables / handoff / status / bibliography`）构造一个 `case_variants.json`，
跑一遍组装，断言：

- 11 个字段全部出现；
- `contract_mapping` 里 **0 个 `satisfied: false`**。

```bash
python3 scripts/selftest.py --out /tmp/st
# 期望 passed=20 / total=20；其中包含 contract_synonyms_covered
```

## 4. 边界

1. **语义正确性不因映射而保证**：字段对上只说明"有内容"，内容是否满足案例要求仍需人读；
2. 若案例要求的字段确实不存在于我们的笔记结构（例如"译者注""参考文献格式检查"），
   会标 `_unmapped` 并说明原因——**不编造**；
3. 字段名极端古怪（如 `field_7`）时映射不到，这属于**案例契约本身不可推断**，
   组装结果的 `contract_mapping` 会明确写出，评审可据此判断；
4. 本表只覆盖常见同义写法，不做模糊语义推断（避免"看起来像就硬填"）。
