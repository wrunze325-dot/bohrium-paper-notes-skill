# 示例（examples）

**本目录全部是示例，不是赛题固定案例的结果。** 示例输出取自公开论文的自测运行，
只用于说明字段形状与接口，不要当作案例答案。

| 文件 | 内容 | 说明 |
|---|---|---|
| `case.example.json` | 输入契约示例：`case_id` / `task` / `output_contract.fields` | 字段名可换，Skill 按语义映射 |
| `sample_paper.md` | 合成小论文（7 节） | 无需 PDF 也能跑通全链路 |
| `notes.example.json` | `notes.json` 的截取示例（2 节 + 4 个知识点） | 完整结构见 `resources/note_template.json` |
| `result.example.json` | `result.json` 的截取示例 | 只演示顶层结构、锚点索引与合同映射 |

## 用示例自跑一遍（约 2 秒）

```bash
SKILL_DIR=/skills/weekly-skill
WORK=/tmp/ex_work; OUT=/tmp/ex_out
mkdir -p "$WORK" "$OUT" /tmp/ex_input
cp "$SKILL_DIR/examples/sample_paper.md" /tmp/ex_input/paper.md
cp "$SKILL_DIR/examples/case.example.json" /tmp/ex_input/case.json

python3 "$SKILL_DIR/scripts/parse_paper.py" --input /tmp/ex_input --out "$WORK"
cat "$WORK/parse_summary.json"      # 期望 status=ok, sections>=6

python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK"    # 此时 notes.json 还没有 → 会 fail，这是预期的
# 把 examples/notes.example.json 当骨架写一版完整 notes.json（示例是截取，需要补全章节），再：
python3 "$SKILL_DIR/scripts/verify_notes.py" --work "$WORK" --min-kp 5
python3 "$SKILL_DIR/scripts/assemble_result.py" --work "$WORK" --out "$OUT" --case /tmp/ex_input/case.json
ls "$OUT"                           # result.json / verification.json / anchors.csv / ...
```

更省事的方式：直接跑 `scripts/selftest.py --out /tmp/selftest`，
它会自动生成合规笔记并验证 13 项全过（包含 8 类缺陷注入），输出 `selftest_report.json`。

## 示例之外的完整版从哪来

- 完整 `notes.json` 结构：`resources/note_template.json`
- 字段定义与机器可判范围：`resources/field_dictionary.json`
- 锚点规范：`resources/anchor_spec.md`
- 真实论文自测运行的关键指标：`docs/SELFTEST.md`
