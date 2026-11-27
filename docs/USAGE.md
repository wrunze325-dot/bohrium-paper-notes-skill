# 使用手册（USAGE）

本手册按"新用户从零到交付"的顺序写，命令可直接复制。环境约定：
Skill 装在 `/skills/weekly-skill`，输入 `/input`，工作区 `/app/work`，输出 `/app/output`。

---

## 0. 环境检查（10 秒）

```bash
python3 --version                     # ≥3.9
python3 -c "import fitz; print('pymupdf', fitz.__version__)" 2>/dev/null \
  || python3 -c "import pdfplumber; print('pdfplumber ok')" 2>/dev/null \
  || echo "没有 PDF 后端：pip install pymupdf"
python3 /skills/weekly-skill/scripts/selftest.py --out /tmp/selftest   # 期望 15/15
```

三种 PDF 后端任意一个即可。都没有时 PDF 解析会失败并如实报告（不会编内容）。

---

## 1. 第一次跑：把一篇论文变成笔记

```bash
SKILL_DIR=/skills/weekly-skill
WORK=/app/work; OUT=/app/output
mkdir -p "$WORK" "$OUT"

python3 "$SKILL_DIR/scripts/parse_paper.py" --input /input --out "$WORK"
cat "$WORK/parse_summary.json"     # 先看解析是否成功
```

`parse_summary.json` 里重点看四项：

- `status`：`ok` 才能继续；`failed` 时看 `paper.json.uncertainties` 与 `next_actions`
- `sections` / `paragraphs`：是否明显偏少（扫描件、加密、双栏错序会露出来）
- `core_roles_missing`：角色识别缺哪些（不影响写笔记，但要在 uncertainty 说明）
- `seconds`：解析耗时（20 页内通常 1-3 秒）

然后读 `$WORK/digest.md`（结构地图 + 摘要 + 图表 + 各节首末段 + 每节段落 id）。
要读细节时按行区间读 `$WORK/full.md`，每段前有 `<!-- p045 p.3 body -->`。

---

## 2. 写 notes.json（唯一需要模型判断的一步）

照 `resources/note_template.json` 复制结构。最小可用版本：

1. `section_notes`：先写 3-5 条（摘要 / 方法 / 结果 / 结论），每条 `purpose` + 2-3 个 `points`
   + 1-2 条带 `anchors`/`quote` 的 `claims`；
2. `paper_card`：7 个字段，能查到的给 `reported`+锚点，查不到的给 `not_reported`+`why`；
3. `knowledge_points`：先给 10-12 条，`term` + `definition` + 1 个锚点。

**先落盘再补**：写完第 1 批就 `verify_notes.py`，看报告补，不要等全写完。

```bash
python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK"        # 看 verify_report.md
python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK" --json # 只要摘要
```

修复循环（通常 2-3 轮）：

| 报告里看到 | 回去改什么 |
|---|---|
| V05 锚点不存在 | `anchors` 里的 id 必须出现在 `paper.json`；从 `digest.md` / `anchors.csv` 抄 |
| V06 引文对不上 | `quote` 换成锚定段落的原文连续片段（≥12 字符），别改写/别翻译 |
| V07 数字找不到 | 数字要么补锚点，要么删；量级写法不用改（核验器按数值归一） |
| V03 章节没覆盖 | 给缺的 `sid` 各补一条 section_note |
| V08 卡片问题 | 补 `status`，`not_reported` 补 `why` |
| V09 知识点重复 | 合并同义 term，其余进 `aliases` |
| V11 claim 无锚点 | 每个 claim 至少 1 个锚点 |

---

## 3. 组装与交付

```bash
python3 "$SKILL_DIR/scripts/assemble_result.py" --work "$WORK" --out "$OUT" --case /input/case.json
ls "$OUT"
```

必须出现在 `/app/output` 的：`result.json`（唯一机器入口）、`verification.json`、
`verify_report.md`、`anchors.csv`、`knowledge_points.jsonl`、`paper_card.json`、`result.md`。

`result.json` 的自查：

```bash
python3 - <<'PY'
import json
r=json.load(open('/app/output/result.json')); v=json.load(open('/app/output/verification.json'))
assert r['case_id'], 'case_id 缺失'
print('status', r['status'], '| verify', v['status'], '| blocking', v['blocking_failures'])
print('contract', {k: x['satisfied'] for k, x in r['contract_mapping'].items()})
PY
```

另看两项交接信息：`next_actions`（可执行清单）与 `handoff`（`status`/`next_suggestion`/`for_human`/`takeover`）。
失败或部分完成时，`handoff.takeover` 给出"去哪继续、看哪些文件"，不必再从 uncertainties 里翻。

`status` 与 `verification.status` 必须自洽：verify 不是 pass 时，`status` 不应写 `success`
（核验器 V12 会拦这种虚报）。

---

## 4. 时间预算（评测条件：64 次模型请求 / 900 秒）

| 阶段 | 模型请求 | 说明 |
|---|---|---|
| 解析 | 0 | 脚本，1-3 秒 |
| 读 digest | 1 | 读 `digest.md`（通常 20-25 KB） |
| 写 notes（分批） | 2-4 | 每批 6-10 节；先骨架后细节 |
| 核验 + 修 | 1-3 | 只看失败项，局部改 |
| 组装 + 自查 | 0-1 | 脚本 + 一次自查 |
| 合计 | 4-9 | 留足余量给长文或异常 |

超长文（>40 页）策略：先写摘要 + 方法 + 结果 + 结论四节，其余在 `limitations_of_notes` 写明未覆盖，
先落盘 partial，再按剩余预算补。

---

## 5. 批处理（同一领域多篇论文，做并排比较）

```bash
for d in /input/case_A /input/case_B /input/case_C; do
  n=$(basename "$d")
  python3 "$SKILL_DIR/scripts/parse_paper.py" --input "$d" --out "/app/work/$n"
  # 每篇写 notes.json 后：
  python3 "$SKILL_DIR/scripts/verify_notes.py" --work "/app/work/$n"
  python3 "$SKILL_DIR/scripts/assemble_result.py" --work "/app/work/$n" \
          --out "/app/output/$n" --case "$d/case.json"
done
# 并排比较：各 case 的 paper_card.json 字段一致，可直接做表
```

`paper_card.json` 字段固定（见 `resources/field_dictionary.json`），因此多篇论文可以并排比较：
研究问题、数据规模、方法条件、主要发现、局限、前提。

---

## 6. 合同字段（output_contract）怎么处理

- `case.json.output_contract.fields` 里每个字段都会被填进 `result.json`，并在
  `contract_mapping[字段]` 里写：来源块、含义、是否满足。
- 字段名不认识时：不静默留空，而是在该字段下写 `{_unmapped:true, why:...}`，
  并在 `contract_mapping` 里说明"完整笔记见 section_notes/paper_card/knowledge_points/answer"。
- 想扩充映射：改 `scripts/assemble_result.py` 顶部的 `FIELD_MAP`（正则 → 语义块）。

---

## 7. 常见问题

| 症状 | 原因 | 处理 |
|---|---|---|
| `parse_summary.status=failed`，paragraphs=0 | 扫描件/加密/损坏 | 看 `uncertainties`；OCR 或要无密码版本；**不要手写笔记内容** |
| 章节数只有 1 | 标题未识别 | 用 `--max-pages` 试读；或按 `full.md` 的段落自行分节并在 uncertainty 说明 |
| 双栏顺序乱 | 版面内核未能分出栏 | 看 `paper.json.layout.columns`；如为 1 但实际双栏，在 uncertainty 写明并人工核对 |
| 表格数字散落 | PDF 表格文字被拆成多段 | 数值锚到引用该表的正文段或图注；别编造单元格 |
| verify 一直 V06 失败 | quote 被改写/翻译 | 复制原文片段；中文释义放 `points`/`value` |
| 组装后合同字段为 `_unmapped` | 字段名不在映射表 | 在 `contract_mapping` 已说明；必要时扩展 `FIELD_MAP` |

---

## 8. 卸载/清理

本 Skill 无安装脚本、无系统依赖注入；删除 `/skills/weekly-skill` 即卸载。
运行产物只写 `/app/work` 与 `/app/output`（以及 `parse_paper.py --out` 指定目录）。
