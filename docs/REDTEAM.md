# 红蓝对抗记录（paper-notes）

> 目的：不用"作者自证"，而是**攻击核验器**：notes.json 最容易出现的问题不是错别字，而是
> 「形式合规、内容空心」——占位符没替换、claim id 复制、局限空着、卡片自相矛盾、
> 引文长到无法核对、所有论断只挂一个锚点。红队的任务就是把这些写进去，看核验器抓不抓。
> 证据等级：本机实测（2026-12-01），脚本 `scripts/redteam_notes.py`，报告 `tests/redteam_notes_report.json`。

---

## 1. 攻击集（6 条）与结果

| id | 类别 | 篡改内容 | 期望判据 | 修复前 | 修复后 |
|---|---|---|---|---|---|
| N01 | placeholder_left | purpose 写成 `<复制 case.json 的 case_id>`、卡片 method 写 `TODO: 填写方法` | V14 占位符 | ❌ 漏 | ✅ 拦下（blocking） |
| N02 | duplicate_claim_id | 同章节两条 claim 用同一个 id | V15 章节内唯一 | ❌ 漏 | ✅ 拦下（blocking） |
| N03 | limitations_empty | `limitations_of_notes = []` | V16 局限已记录 | ❌ 漏 | ✅ 拦下（major） |
| N04 | card_self_conflict | `data` 既 reported 又进 `not_reported` | V17 卡片不矛盾 | ❌ 漏 | ✅ 拦下（major） |
| N05 | quote_too_long | 把锚点段落文本重复 4 次当 quote（4556 字符） | V18 引文可核对 | ❌ 漏（之前只当 V06 偶发） | ✅ 拦下（major） |
| N06 | anchor_concentration | 所有 claim 锚点都改成同一个段落 | V06/V19 | ⚠️ 靠 V06 副作用 | ✅ 拦下 + V19 提示 |

**修复前 2/6，修复后 6/6；对照 0 误报**（K01 合规笔记必须通过；K02 空 purpose 必须被 V10 抓）。

## 2. 新增判据（v1.2.0）

| 编号 | 级别 | 判什么 | 为什么 |
|---|---|---|---|
| V14 | blocking | 模板占位符（`<…>` / `TODO` / `待填写` / `示例值`）残留 | 占位符说明只复制了模板，没真正写笔记 |
| V15 | blocking | claim id 在**章节内**唯一 | 下游引用/回指会串（跨章节同名允许，只提示） |
| V16 | major | `limitations_of_notes` 至少 1 条 | 评审需要知道这份笔记自己知道哪些没做到 |
| V17 | major | 卡片同一字段不得既 reported 又 not_reported | 自相矛盾的卡片比空卡片更糟 |
| V18 | major | quote ≤ 600 字符 | 过长的"引文"无法逐字核对，且掩盖真正被引用的那句 |
| V19 | minor | claim ≥8 时单个锚点占比 ≤60% | 否则锚点退化成"一个笼统出处" |

**刻意不做**：claim 文本与 quote 的语义矛盾（如 quote 说"无显著差异"、claim 写"显著提升"）——
机器不判语义，归 `human_review`。这条写在 `docs/QA.md`，不假装能判。

## 3. 回归

| 检查 | 结果 |
|---|---|
| `python3 scripts/selftest.py` | **19/19**（17 类缺陷注入 + 2 条交接断言） |
| `python3 scripts/redteam_notes.py --work <dir>` | **6/6**、对照 0 误报 |
| 真实论文笔记（Attention，22 节 / 38 claim） | 仍有 `pass`：锚点 53/53、引文 67/67、数字 107/107 |
| 真实材料 A/B | 模板形态 fail（覆盖 0.0455）→ 本 Skill pass（1.0），未回归 |

## 4. 边界

1. **6/6 只说明这 6 类被拦下**，不证明核验器无盲点；攻击集由我构造，覆盖受想象限制。
2. 检测到 ≠ 判对级别：V16/V17/V18 定为 major 是取舍，不是客观标准。
3. 红队用一份真实论文的笔记（Attention）作底，篡改后跑核验器——换一份论文结论可能不同。
4. 语义类缺陷（概括不准、断言强度被改、局限是否作者所述）**不在这套判据里**，必须人读。

## 5. 复跑

```bash
# 需要有 paper.json + notes.json 的工作目录（parse + 手写 notes 后）
python3 scripts/redteam_notes.py --work <work>
cat <work>/redteam_notes_report.json
```
