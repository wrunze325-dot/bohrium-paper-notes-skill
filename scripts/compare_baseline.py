#!/usr/bin/env python3
"""compare_baseline.py — 同一篇论文、同一套核验器，比较两种"笔记形态"：

  A) baseline：通用摘要模板（通篇摘要 + 背景/方法/结果/结论四段式，无段落锚点、无原文引文）
  B) skill   ：本 Skill 要求的锚点化章节笔记（notes.json）

注意：这里对照的是**笔记形态**（模板摘要 vs 锚点笔记），不是"基础 Agent vs Skill Agent"的
模型对照实验——后者由评测平台用同论文、同预算跑，参赛者不应自造模型成绩。本脚本只给出
可复现、可独立核验的形态差异，用于说明锚点带来的可核验性差别。

用法：
  python3 compare_baseline.py --work /app/work [--json]
输出：<work>/baseline_notes.json（模板形态样例）、<work>/compare.json、stdout 对照表
"""
from __future__ import annotations

import argparse
import json
import os
import sys

import notelib as N
import verify_notes as V


def build_baseline(paper):
    """按"通用摘要模板"造一份基线笔记：结构像摘要、没有逐段锚点。"""
    meta = paper.get("meta") or {}
    ab = paper.get("abstract") or {}
    sections = paper.get("sections") or []
    paras = paper.get("paragraphs") or []
    body = [p for p in paras if p["kind"] == "body"]
    # 模板四段：从正文里按位置粗取（模拟"通读后写摘要"）
    def pick(frac):
        pool = [p for p in body if p["char_len"] > 120]
        if not pool:
            return None
        return pool[min(len(pool) - 1, int(len(pool) * frac))]

    picks = {"background": pick(0.15), "method": pick(0.35),
             "results": pick(0.7), "conclusion": pick(0.95)}
    points = []
    for k, p in picks.items():
        if p:
            points.append(f"{k}: {N.norm_ws(p['text'])[:200]}")
    return {
        "schema": "paper-notes/notes/v1",
        "case_id": (paper.get("case") or {}).get("case_id"),
        "doc": {"title": meta.get("title"), "paper_type": "empirical", "language": "en",
                "notes_language": "zh",
                "one_sentence": "本文提出一种方法并取得更好结果。"},
        "section_notes": [
            {"sid": "S1", "title": sections[0]["title"] if sections else "Summary",
             "role": "abstract", "purpose": "通篇摘要（通用模板）",
             "method": "", "results": "",
             "points": points or ["（模板摘要占位）"],
             "claims": [{"id": "C1", "text": "本文提出的方法在实验中取得更好结果",
                         "type": "finding", "anchors": [], "quote": ""}],
             "anchors": [], "uncertainty": None}
        ],
        "paper_card": {
            "research_question": {"value": "研究一个问题", "status": "reported", "anchors": []},
            "data": {"value": "使用了若干数据集", "status": "reported", "anchors": []},
            "method": {"value": "提出一种方法", "status": "reported", "anchors": []},
            "main_findings": [{"value": "效果更好", "status": "reported", "anchors": []}],
            "limitations": [{"value": "", "status": "not_reported", "why": "模板未涉及"}],
            "preconditions": [{"value": "", "status": "not_reported", "why": "模板未涉及"}],
            "contributions": [{"value": "提出一种方法", "status": "reported", "anchors": []}],
            "not_reported": [],
        },
        "knowledge_points": [
            {"id": "K1", "type": "method", "term": "the proposed method", "aliases": [],
             "definition": "本文提出的方法", "anchors": [], "quote": "", "related": []}
        ],
        "limitations_of_notes": ["通用摘要模板：没有逐段锚点，无法逐条回原文核对"],
        "uncertainties": [],
        "contract_notes": {},
        "status": "success",
        "status_reason": "",
    }


def summarise(verdict):
    m = verdict.get("metrics") or {}
    return {
        "status": verdict.get("status"),
        "blocking_failures": [x.split()[0] for x in verdict.get("blocking_failures") or []],
        "section_coverage": m.get("V03.all_coverage"),
        "anchor_resolution": m.get("V05.resolution_rate"),
        "quote_fidelity": m.get("V06.fidelity_rate"),
        "number_fidelity": m.get("V07.fidelity_rate"),
        "card_completeness": m.get("V08.completeness"),
        "kp_unique": m.get("V09.unique_terms"),
        "claims_without_anchor": m.get("V11.claims_without_anchor"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="同一论文、同一核验器：模板摘要 vs 锚点笔记")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    paper = N.load_json(os.path.join(args.work, "paper.json"))
    if not paper:
        print(json.dumps({"error": "paper.json 缺失，先跑 parse_paper.py"}, ensure_ascii=False))
        return 2
    base = build_baseline(paper)
    base_path = os.path.join(args.work, "baseline_notes.json")
    N.dump_json(base_path, base)
    # 先读 Skill 的核验结果（V.run 会覆盖 verification.json，必须先缓存）
    skill_path = os.path.join(args.work, "verification.json")
    sv = N.load_json(skill_path)
    if not sv:
        sv, _ = V.run(args.work)
        sv = N.load_json(skill_path) or sv
    skill_snapshot = json.loads(json.dumps(sv))
    # 基线核验（临时覆盖 verification.json）
    bv, _ = V.run(args.work, None, base_path, min_kp=1, min_findings=1)
    # 还原 Skill 的核验结果，避免后续 assemble 用到基线结果
    N.dump_json(skill_path, skill_snapshot)
    sv = skill_snapshot
    out = {"schema": "paper-notes/compare/v1",
           "case_id": (paper.get("case") or {}).get("case_id"),
           "basis": "同一 paper.json、同一 verify_notes.py；对照的是笔记形态，不是模型对照实验",
           "baseline": summarise(bv), "skill": summarise(sv)}
    N.dump_json(os.path.join(args.work, "compare.json"), out)
    if args.json:
        print(json.dumps(out, ensure_ascii=False))
        return 0
    rows = [("verification.status", "status"), ("章节覆盖率 V03", "section_coverage"),
            ("锚点解析率 V05", "anchor_resolution"), ("引文保真率 V06", "quote_fidelity"),
            ("数字保真率 V07", "number_fidelity"), ("卡片完整度 V08", "card_completeness"),
            ("无锚点 claim 数 V11", "claims_without_anchor")]
    print(f"| 指标 | baseline（通用摘要模板） | skill（锚点化笔记） |")
    print("|-|-|-|")
    for label, key in rows:
        print(f"| {label} | {out['baseline'].get(key)} | {out['skill'].get(key)} |")
    print(f"\n基线 blocking 失败: {out['baseline']['blocking_failures']}")
    print(f"Skill  blocking 失败: {out['skill']['blocking_failures']}")
    print("\n对照口径：同一篇论文解析结果 + 同一核验器；不是模型 vs 模型的对照实验。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
