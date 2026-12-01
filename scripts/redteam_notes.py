#!/usr/bin/env python3
"""redteam_notes.py — 对 notes 核验器（verify_notes.py）做红蓝对抗。

攻击思路：notes.json 是"人写的产物"，最容易被塞进「形式合规但内容空心」的东西——
模板占位符没替换、claim id 复制、limitations 空着、卡片 not_reported 与 reported 自相矛盾、
引文超长到无法核对、所有论断只挂一个锚点。这些都不是"错别字"，而是**可交付性缺陷**。

对照组（必须不被误报）：正常锚点、正常数字、正常空 purpose 之外的合法结构。

用法：
  python3 scripts/redteam_notes.py --work <含 paper.json + notes.json 的目录>
输出：<work>/redteam_notes_report.json 与 stdout 摘要
"""
import argparse
import copy
import json
import os
import sys
import tempfile
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import notelib as N     # noqa: E402
import verify_notes as V  # noqa: E402

try:
    sys.stdout.reconfigure(encoding="utf-8")
except Exception:
    pass


def _first_claim(notes):
    for sn in notes.get("section_notes") or []:
        for c in sn.get("claims") or []:
            if c.get("anchors"):
                return sn, c
    return None, None


def _some_para_text(paper, pid):
    for p in paper.get("paragraphs") or []:
        if p["pid"] == pid:
            return p.get("text") or ""
    return ""


# ------------------------------------------------------------------ #
# 攻击集：每条都改了「交付可信度」，不是改措辞
# ------------------------------------------------------------------ #
def attacks(paper, notes):
    a = []
    # A. 模板占位符没替换
    def m_placeholder(n):
        n["section_notes"][0]["purpose"] = "<复制 case.json 的 case_id，不要改写>"
        n["paper_card"]["method"]["value"] = "TODO: 填写方法"
    a.append(dict(id="N01", cat="placeholder_left", expect="placeholder_check",
                  why="模板占位符 <…>/TODO 写进了 purpose 与卡片，说明只是复制模板没填",
                  mutate=m_placeholder))

    # B. 同一章节内 claim id 重复
    def m_dupid(n):
        for sn in n["section_notes"]:
            claims = sn.get("claims") or []
            if len(claims) >= 2 and claims[0].get("id"):
                claims[1]["id"] = claims[0]["id"]
                return
    a.append(dict(id="N02", cat="duplicate_claim_id", expect="claim_id_unique",
                  why="同一章节两条 claim 用同一个 id：下游引用/回指会串",
                  mutate=m_dupid))

    # C. limitations_of_notes 空着（题面要求记录局限）
    def m_nolim(n):
        n["limitations_of_notes"] = []
    a.append(dict(id="N03", cat="limitations_empty", expect="notes_limitations",
                  why="笔记层局限为空：评审无法判断这份笔记自己知道哪些没做到",
                  mutate=m_nolim))

    # D. 卡片 not_reported 与 reported 自相矛盾
    def m_cardconflict(n):
        card = n["paper_card"]
        if isinstance(card.get("data"), dict) and card["data"].get("status") == "reported":
            card.setdefault("not_reported", []).append(
                {"field": "data", "why": "原文未报告数据（与上面的 reported 冲突）"})
    a.append(dict(id="N04", cat="card_self_conflict", expect="card_conflict",
                  why="同一字段既 reported 又 not_reported：卡片自相矛盾",
                  mutate=m_cardconflict))

    # E. 超长引文（无法逐字核对）
    def m_longquote(n):
        sn, c = _first_claim(n)
        text = _some_para_text(paper, c["anchors"][0])
        c["quote"] = (text + " ") * 4
    a.append(dict(id="N05", cat="quote_too_long", expect="quote_length",
                  why="quote 长到几百字符：既无法逐字核对，也掩盖了真正被引用的那句",
                  mutate=m_longquote))

    # F. 锚点集中：绝大多数 claim 只挂同一个段落
    def m_anchor_hog(n):
        pid = None
        for sn in n["section_notes"]:
            for c in sn.get("claims") or []:
                if c.get("anchors"):
                    pid = c["anchors"][0]
                    break
            if pid:
                break
        if pid:
            for sn in n["section_notes"]:
                for c in sn.get("claims") or []:
                    c["anchors"] = [pid]
    a.append(dict(id="N06", cat="anchor_concentration", expect="anchor_spread",
                  why="所有论断都挂同一个段落：锚点退化成同一个笼统出处",
                  mutate=m_anchor_hog))

    return a


CONTROLS = [
    dict(id="K01", cat="valid_notes", expect_pass=True,
         why="不改任何东西：合规笔记必须通过", mutate=lambda n: None),
    dict(id="K02", cat="known_defect", expect_pass=False,
         why="purpose 留空是真实缺陷，必须被 V10 抓到（反例对照）",
         mutate=lambda n: n["section_notes"][0].__setitem__("purpose", "")),
]


def run_attacks(work, paper_path, notes_path):
    paper = N.load_json(paper_path)
    good = N.load_json(notes_path)
    rows = []
    for atk in attacks(paper, good):
        n = copy.deepcopy(good)
        try:
            atk["mutate"](n)
        except Exception as exc:
            rows.append({"id": atk["id"], "category": atk["cat"], "attack": atk["why"],
                         "mutate_error": repr(exc), "detected": False})
            continue
        tmp = tempfile.mkdtemp(prefix="notes-redteam-")
        try:
            shutil.copyfile(paper_path, os.path.join(tmp, "paper.json"))
            np = os.path.join(tmp, "notes.json")
            N.dump_json(np, n)
            verdict, _ = V.run(tmp, None, np, 1, 1)
            hard = [c["id"] + " " + c["name"] for c in verdict["checks"]
                    if not c["ok"] and c["severity"] in ("blocking", "major")]
            soft = [c["id"] + " " + c["name"] for c in verdict["checks"]
                    if not c["ok"] and c["severity"] not in ("blocking", "major")]
            rows.append({"id": atk["id"], "category": atk["cat"], "attack": atk["why"],
                         "expected": atk["expect"], "detected": bool(verdict["checks"]) and (
                             not verdict["blocking_failures"] and not verdict["major_failures"]
                             and False or bool(verdict["blocking_failures"] or verdict["major_failures"])),
                         "verification_status": verdict["status"],
                         "hard": hard, "soft": soft})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    ctrl = []
    for c in CONTROLS:
        n = copy.deepcopy(good)
        c["mutate"](n)
        tmp = tempfile.mkdtemp(prefix="notes-ctrl-")
        try:
            shutil.copyfile(paper_path, os.path.join(tmp, "paper.json"))
            np = os.path.join(tmp, "notes.json")
            N.dump_json(np, n)
            verdict, _ = V.run(tmp, None, np, 1, 1)
            hard = [x["id"] for x in verdict["checks"]
                    if not x["ok"] and x["severity"] in ("blocking", "major")]
            ok = (verdict["status"] == "pass") == bool(c.get("expect_pass", True))
            ctrl.append({"id": c["id"], "category": c["cat"], "control": c["why"],
                         "expect_pass": c.get("expect_pass", True),
                         "as_expected": ok, "status": verdict["status"],
                         "hard_failures": hard})
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return rows, ctrl


def main(argv=None):
    ap = argparse.ArgumentParser(description="notes 核验器红蓝对抗")
    ap.add_argument("--work", required=True, help="含 paper.json 与 notes.json 的目录")
    ap.add_argument("--out", default=None)
    args = ap.parse_args(argv)
    work = os.path.abspath(args.work)
    rows, ctrl = run_attacks(work, os.path.join(work, "paper.json"),
                             os.path.join(work, "notes.json"))
    caught = sum(1 for r in rows if r.get("detected"))
    fp = [c for c in ctrl if not c["as_expected"]]
    report = {
        "schema": "paper-notes/redteam/v1",
        "fixture": os.path.join(work, "notes.json"),
        "method": ("对 notes.json 做「形式合规但内容空心」的篡改（占位符/id 重复/局限为空/"
                   "卡片自相矛盾/超长引文/锚点集中），看 verify_notes.py 是否拦下；"
                   "另有 2 条对照：合规笔记须通过、空 purpose 须被抓。"),
        "attacks_total": len(rows), "attacks_detected": caught,
        "detection_rate": round(caught / len(rows), 4) if rows else 1.0,
        "blind_spots": [r["id"] + ":" + r["category"] for r in rows if not r.get("detected")],
        "controls": ctrl,
        "control_false_positives": [c["id"] for c in fp],
        "rows": rows,
        "limits": ["攻击集由本轮构造，覆盖受想象限制；不能证明无盲点。",
                   "检测到 ≠ 判对级别；级别是否合适仍需人看。"],
    }
    out = args.out or os.path.join(work, "redteam_notes_report.json")
    N.dump_json(out, report)
    print(json.dumps({"attacks": f"{caught}/{len(rows)}", "detection_rate": report["detection_rate"],
                      "blind_spots": report["blind_spots"],
                      "controls_fp": report["control_false_positives"],
                      "out": os.path.abspath(out)}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
