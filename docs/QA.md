# 核验口径与已知误报（QA）

本文件说明 `verify_notes.py` 的 13 项检查各自判什么、边界在哪、哪些必须人工确认。
判定代码在 `scripts/verify_notes.py`，文本归一在 `scripts/notelib.py`（阅读顺序按 pid 数字序拼接）。

---

## 检查项总表

| ID | 名称 | 级别 | 判定规则 | 可通过门槛 |
|---|---|---|---|---|
| V01 | notes.json 结构 | blocking | JSON 可解析；含 `case_id/section_notes/paper_card/knowledge_points/status`；各块类型正确 | 无缺失 |
| V02 | case_id 一致 | blocking | `notes.case_id` == `case.json.case_id` | 完全相等 |
| V03 | 章节覆盖 | blocking | 含正文的章节（排除参考文献/致谢/附录）都要有 section_note；核心角色覆盖率过低才升级失败 | 缺口 ≤ max(2, 25%) |
| V04 | 章节对齐 | major | `sid` 存在；`title` 与原文一致（可容忍编号前缀差异）；顺序递增 | 0 例 |
| V05 | 锚点解析 | blocking | 笔记中所有 `anchors` 必须存在于 `paper.json` | 解析率 1.0 |
| V06 | 引文保真 | blocking | `quote` 是锚定段落（按 pid 序拼接）的原文子串（exact 或 loose） | 全部命中 |
| V07 | 数字保真 | major | 笔记中的数值（含 `numbers` 字段）必须出现在锚定段落或全文 | 无"全文都没有" |
| V08 | 卡片字段 | blocking | 7 字段逐个检查 `status` 合法、`reported` 有 value+anchors、`not_reported` 有 why；`main_findings` ≥2 | 全部合规 |
| V09 | 知识点质量 | major | 数量 ≥10；`term` loose 归一唯一；`id` 唯一；每条有可解析锚点与 definition；`aliases` 不与其它 term 冲突 | 0 例 |
| V10 | 结构完整 | major | 每条 section_note 有 `purpose`；`points` ≤8；方法/结果节应有 claim（缺则提示不判失败） | 0 例 |
| V11 | claim 有锚点 | blocking | 每个 claim 有 `anchors`；`type` 在允许集合 | 0 例 |
| V12 | 状态诚实 | major | `status=success` 时章节覆盖 ≥0.9 且锚点解析 ≥0.95；`partial/failed` 必须有 `status_reason` | 自洽 |
| V13 | 合同字段说明 | major | 若 `case.json` 声明 `output_contract.fields`，`contract_notes` 应说明来源 | 允许说明性缺失 |

退出码：`0`=pass（无 blocking/major 失败）、`1`=partial（有 major）、`2`=fail（有 blocking）。

---

## 各检查的边界与已知误报

### V03 章节覆盖

- **角色识别是启发式**：标题写成"3. Deep Residual Learning"这类非标准名的章节可能被记为 `other`。
  因此核心角色覆盖低**只在 <0.5 时**升级为失败，否则只提示。
- **正文量极少的章节**（只有一句过渡语）仍要求成条；如果确实无内容可写，给一条 `purpose` 为
  "过渡/无独立内容"的短笔记即可。
- **参考文献/致谢/附录**不强制成条（避免为凑覆盖写噪声）。
- 已知误报：把章节标题识别成正文、导致 `sections` 少一节时会报缺，但通常只缺 1 节，不会触发失败阈值。

### V04 章节对齐

- `title` 比较前会去掉编号前缀与多余空格；"1Introduction" 与 "1 Introduction" 视为一致。
- 中文笔记若自行翻译了章节标题，会判不一致——**这属于真实错误**（笔记骨架应保留原文标题），请改回。

### V05 / V06 锚点与引文

- V06 的 loose 模式会去所有非字母数字，因此**短句可能误命中**。所以 `quote` 建议 ≥12 字符；
  短 quote 会记为 `V06.short`（提示，不失败），请自觉补长。
- 中文 `quote` 若检测为"中文释义型"（CJK 占比 >0.5 且锚定段落是英文），不计入编造，
  按 loose 计并进 human_review；但**规范做法是 quote 保留原文**。
- 已知误报：PDF 把一句话拆成多个块时，若 quote 跨块而只给了一个锚点，会判 fail。
  正确做法是把涉及的 pid 都放进 `anchors`（核验器按 pid 顺序拼接后匹配）。

### V07 数字保真

- 量级写法已归一：`4.5 million` = `450万` = `4.5e6`；`36M` = `3600万`；`10^{-9}` = `1e-9`。
- 数值比较用浮点相等（round 12 位），因此 `0.10` 与 `0.1` 相同。
- 已知误报：PDF 上标丢失时 `10^−9` 可能被抽成 `10 9`，此时若笔记写 `1e-9` 会判"全文都没有"。
  处理：把该数字写进 `uncertainties` 或改用段落锚点覆盖含上标的原文片段。
- 数字只在全文出现、不在锚定段落 → 只记 `in_paper_only` 提示（不算失败），建议扩锚点。

### V08 卡片字段

- `limitations` 常见争议：作者没写单列局限章节时，**不要编**；用 `not_reported` + `why` 是正解。
  若把"读者视角的局限"写成作者局限，机器不会拦（它只看有没有锚点），但人工复核会扣分。
- `main_findings` ≥2 条是硬要求；一条也可以表达多发现，但请拆成多条便于比较。

### V09 知识点

- `term` 用 loose 归一比较（忽略大小写/连字符/空格），因此 "self-attention" 与 "Self Attention"
  会被判重复，需要合并（其余进 `aliases`）。
- `aliases` 冲突判定：某条的 alias 恰好等于另一条的 term → 判冲突。
- 已知误报：不同章节对同一缩写给出不同展开（如 "FFN"）时，应统一到一个 term，其余进 aliases。

### V12 状态诚实

- 这一项专治"只写了摘要却说 success"。阈值：章节覆盖 ≥0.9 且锚点解析 ≥0.95 才允许 success。
- 长文只写四节时，请写 `partial` + `status_reason`（例如"仅覆盖摘要/方法/结果/结论，其余未写"）。

---

## 必须人工确认的事项（工具不下结论）

1. 每节的 `purpose` / `points` 是否准确概括了该节，而不是套话。
2. `claim` 的断言强度：有没有把"在小数据集上提升"写成"普遍提升"；限定条件有没有被删。
3. `limitations` / `preconditions` 是否确实是作者所述（而不是笔记作者的判断）。
4. 中文释义与原文 quote 是否语义等价（工具只做子串匹配，不做语义判断）。
5. 知识点 `related` 关系是否合理（工具不推断语义关系）。
6. 图表数值是否需要逐格核对（表格结构未被结构化时，工具只能保证引用位置真实）。

---

## 复现核验

```bash
python3 scripts/verify_notes.py --work /app/work            # 人读报告
python3 scripts/verify_notes.py --work /app/work --json      # 机器摘要
python3 scripts/verify_notes.py --work /app/work --min-kp 5  # 调整知识点数量门槛（小论文/自测）
```

报告中的 `metrics` 是可直接写进论文/回执的数值（如 `V05.resolution_rate`），
但**只代表"锚点与引文可核验"，不代表"笔记内容正确"**。
