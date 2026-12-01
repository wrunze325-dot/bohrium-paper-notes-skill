#!/usr/bin/env python3
"""assemble_result.py — 把 paper.json + notes.json + verification.json 组装成
/app/output/result.json（含 case.json 声明的全部 output_contract 字段、case_id、状态、
证据、不确定性与变更记录），并导出可继续使用的笔记工件。

契约优先：字段名以 /input/case.json 的 output_contract 为准；字段名不认识时按语义近似映射，
并在 contract_mapping 里写明"这个字段由哪一块满足/为什么没满足"，不静默留空。

产出（都在 --out，默认 /app/output）：
  result.json            主结果：case_id + 合同字段 + 证据/状态/不确定性/变更记录
  result.md              人读版（按论文章节顺序）
  notes.md               笔记正文（章节笔记 + 卡片 + 知识点）
  paper_card.json        可跨论文并排比较的卡片
  knowledge_points.jsonl 可检索知识点（一行一条）
  anchors.csv            锚点清单（pid, 页码, 出处首句）
  verification.json / verify_report.md  机械核验结果
  digest.md / full.md    解析证据（阅读地图与全文分段）
  artifacts_manifest.json 每个产物的 sha256 + 锚点解析统计
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import sys

import notelib as N

SCHEMA = "paper-notes/result/v1"

# 合同字段 → 语义来源（按优先级匹配；支持复数/下划线/连字符归一）
FIELD_MAP = [
    (r"^(section_?notes?|sections?|chapter_?notes?|notes?|structured_?notes?|"
     r"summary_?by_?section|section_?summaries?|chapter_?summaries?|per_?section_?summary|"
     r"notes_?by_?section)$",
     "section_notes", "按论文原章节顺序的章节笔记"),
    (r"^(paper_?card|card|paper_?summary_?card|metadata|facts?|paper_?profile|"
     r"profile|card_?fields|paper_?metadata)$",
     "paper_card", "统一字段的论文卡片（问题/数据/方法/发现/局限/前提/贡献）"),
    (r"^(knowledge_?points?|knowledge|kps?|concepts?|terms?|concept_?list|key_?points?|"
     r"knowledge_?items|concepts_?list|terms_?list|entities|glossary|key_?concepts)$",
     "knowledge_points", "可检索知识点清单"),
    (r"^(anchors?|evidence|sources?|citations?|source_?links?|provenance|locators?|"
     r"evidence_?links|quotes|source_?map|grounding|citations_?map)$",
     "anchors", "锚点索引：每条笔记回到原文的 pid/页码/引文"),
    (r"^(answer|final_?answer|response|output|content|notes?_?md|note|result_?text|"
     r"markdown|report|notes_?text)$",
     "answer", "按章节顺序的自洽答案（Markdown）"),
    (r"^(summary|short_?summary|executive_?summary|abstract|overview)$",
     "summary", "概要：一句话结论 + 主要发现 + 章节目的清单"),
    (r"^(claims?|claim_?list|assertions?)$",
     "claims", "扁平化的可复核论断清单（含章节、锚点、引文）"),
    (r"^(verification|verify|self_?check|checks|validation|audit)$",
     "verification", "机械核验结果（锚点/引文/数字/覆盖）"),
    (r"^(status|run_?status|outcome)$", "status_block", "运行状态"),
    (r"^(uncertaint(y|ies)|limits?|caveats?|unknowns|open_?questions|not_?reported)$",
     "uncertainties", "不确定性与未报告项"),
    (r"^(limitations?|limits_?of_?notes|weaknesses|risks)$", "limitations_of_notes",
     "笔记与论文的局限"),
    (r"^(outline|structure|toc|section_?map|sections?_?outline|chapter_?map|"
     r"section_?outline|structure_?map|section_?structure)$",
     "outline", "章节树（sid/标题/角色/页码/段数）"),
    (r"^(figures?|tables?|equations?|captions?|display_?items?|figures_?tables|"
     r"tables_?figures|assets)$", "display_items", "图表公式清单（带锚点）"),
    (r"^(references?|bibliography|bib|refs|bibliography_?list)$", "references", "参考文献"),
    (r"^(handoff|next_?steps?|follow_?up|next_?actions?)$", "handoff",
     "交接信息（给下一个 agent/人的下一步）"),
    (r"^(change_?log|changelog|revision_?notes|revisions|history)$", "change_log", "变更记录"),
    (r"^(case_?id|id|input_?id|task_?id)$", "case_id", "输入标识"),
]
RESERVED_KEYS = {"schema", "case_id", "task", "status", "status_reason", "confidence",
                 "sources", "output_contract", "contract_mapping", "verification",
                 "uncertainties", "limitations_of_notes", "change_log", "section_notes",
                 "paper_card", "knowledge_points", "anchors", "outline", "display_items",
                 "references", "answer", "artifacts", "next_actions", "handoff"}


def log(msg):
    sys.stderr.write(f"[assemble] {msg}\n")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_field(name):
    return re.sub(r"[^a-z0-9_]", "", str(name).lower().replace("-", "_").replace(" ", "_"))


def classify(field):
    f = norm_field(field)
    for pat, key, desc in FIELD_MAP:
        if re.match(pat, f):
            return key, desc
    # 关键词兜底
    for kw, key, desc in (
        ("section", "section_notes", "章节笔记"), ("card", "paper_card", "论文卡片"),
        ("knowledge", "knowledge_points", "知识点"), ("point", "knowledge_points", "知识点"),
        ("anchor", "anchors", "锚点"), ("source", "anchors", "锚点"),
        ("answer", "answer", "答案文本"), ("verif", "verification", "核验结果"),
        ("status", "status_block", "状态"), ("uncertain", "uncertainties", "不确定性"),
        ("limit", "limitations_of_notes", "局限"), ("outline", "outline", "章节树"),
        ("figure", "display_items", "图表"), ("table", "display_items", "图表"),
        ("reference", "references", "参考文献"),
    ):
        if kw in f:
            return key, desc + "（近似映射）"
    return None, None


def build_answer(paper, notes, verification):
    """按论文章节顺序生成 Markdown 答案：不套通用摘要模板，骨架=论文骨架。"""
    meta = paper.get("meta") or {}
    card = notes.get("paper_card") or {}
    by_sid = {s["sid"]: s for s in paper.get("sections") or []}
    L = []
    L.append(f"# {meta.get('title') or (notes.get('doc') or {}).get('title') or '论文笔记'}")
    L.append("")
    doc = notes.get("doc") or {}
    if doc.get("one_sentence"):
        L.append(f"**一句话**：{doc['one_sentence']}")
        L.append("")
    src = paper.get("source") or {}
    L.append(f"- 原文：{os.path.basename(src.get('path') or '')} · {src.get('pages')} 页 · "
             f"解析后端 {src.get('backend')} · sha256 `{str(src.get('sha256'))[:16]}…`")
    L.append(f"- 结构：{len(paper.get('sections') or [])} 节 / "
             f"{len(paper.get('paragraphs') or [])} 个段落单元 / "
             f"图 {len(paper.get('figures') or [])} · 表 {len(paper.get('tables') or [])} · "
             f"公式 {len(paper.get('equations') or [])} · 参考文献 {(paper.get('references') or {}).get('count', 0)}")
    L.append(f"- 核验：{verification.get('status')}（详见 verification.json）")
    L.append("")
    # 卡片速览
    L.append("## 论文卡片（速览）")
    L.append("")
    L.append("| 字段 | 内容 | 出处 |")
    L.append("|-|-|-|")
    for f in ("research_question", "data", "method", "main_findings", "limitations",
              "preconditions", "contributions"):
        val = card.get(f)
        vals = val if isinstance(val, list) else ([val] if val else [])
        for i, v in enumerate(vals):
            if not isinstance(v, dict):
                continue
            text = v.get("value") or v.get("why") or ""
            st = v.get("status")
            anc = ", ".join(v.get("anchors") or []) or "—"
            L.append(f"| {f}{'' if len(vals) == 1 else '[' + str(i + 1) + ']'} | "
                     f"{str(text).replace('|', '/')}（{st}） | {anc} |")
    nr = card.get("not_reported") or []
    if nr:
        L.append("")
        L.append("**原文未报告**：")
        for it in nr:
            L.append(f"- {it.get('field')}：{it.get('why')}")
    L.append("")
    # 章节笔记（按原文章节顺序）
    L.append("## 章节笔记（顺序 = 论文顺序）")
    L.append("")
    notes_by_sid = {sn.get("sid"): sn for sn in notes.get("section_notes") or []}
    for s in paper.get("sections") or []:
        sn = notes_by_sid.get(s["sid"])
        if not sn:
            continue
        role = s.get("role_effective") or s.get("role")
        pages = f"p.{s['page_start']}" + (f"-{s['page_end']}" if s['page_end'] != s['page_start'] else "")
        L.append(f"### {s['sid']} {s['title']}  `[{role}]` {pages}")
        L.append("")
        if sn.get("purpose"):
            L.append(f"- **目的**：{sn['purpose']}")
        if sn.get("method"):
            L.append(f"- **方法/材料**：{sn['method']}")
        if sn.get("results"):
            L.append(f"- **结果/结论**：{sn['results']}")
        pts = sn.get("points") or []
        if pts:
            L.append("- **要点**：")
            for p in pts:
                L.append(f"  - {p}")
        claims = sn.get("claims") or []
        if claims:
            L.append("- **可复核论断**：")
            for c in claims:
                L.append(f"  - [{c.get('id')}] {c.get('text')} — 出处 {', '.join(c.get('anchors') or [])}"
                         + (f"，原文：“{c.get('quote')}”" if c.get("quote") else ""))
        if sn.get("uncertainty"):
            L.append(f"- **不确定**：{sn['uncertainty']}")
        L.append("")
    # 知识点
    kps = notes.get("knowledge_points") or []
    if kps:
        L.append("## 知识点（可检索）")
        L.append("")
        L.append("| id | 类型 | 术语 | 定义 | 别名 | 出处 |")
        L.append("|-|-|-|-|-|-|")
        for kp in kps:
            L.append(f"| {kp.get('id')} | {kp.get('type')} | {kp.get('term')} | "
                     f"{str(kp.get('definition') or '').replace('|', '/')} | "
                     f"{', '.join(kp.get('aliases') or []) or '—'} | "
                     f"{', '.join(kp.get('anchors') or []) or '—'} |")
        L.append("")
    # 局限/不确定
    L.append("## 局限与不确定性")
    L.append("")
    if notes.get("limitations_of_notes"):
        for x in notes["limitations_of_notes"]:
            L.append(f"- 笔记局限：{x}")
    for u in notes.get("uncertainties") or []:
        L.append(f"- [{u.get('kind')}] {u.get('item')}：{u.get('detail')}")
    for u in paper.get("uncertainties") or []:
        L.append(f"- [解析] {u.get('kind')}：{u.get('reason') or u}")
    L.append("")
    L.append("## 复核入口")
    L.append("")
    L.append("- `verification.json`：每条检查的通过情况与失败明细")
    L.append("- `anchors.csv`：全部锚点（pid → 页码 → 出处首句）")
    L.append("- `full.md`：带 pid 的全文分段，可逐条回查")
    L.append("- `knowledge_points.jsonl`：一行一条，可直接检索/入库")
    return "\n".join(L)


def build_anchors_index(paper, notes):
    idx = N.anchor_index(paper)
    used = {}
    for sn in notes.get("section_notes") or []:
        for a in sn.get("anchors") or []:
            used.setdefault(a, []).append(f"section:{sn.get('sid')}")
        for c in sn.get("claims") or []:
            for a in c.get("anchors") or []:
                used.setdefault(a, []).append(f"claim:{c.get('id')}")
    card = notes.get("paper_card") or {}
    for f, v in card.items():
        vals = v if isinstance(v, list) else [v]
        for i, item in enumerate(vals):
            if isinstance(item, dict):
                for a in item.get("anchors") or []:
                    used.setdefault(a, []).append(f"card:{f}[{i}]")
    for kp in notes.get("knowledge_points") or []:
        for a in kp.get("anchors") or []:
            used.setdefault(a, []).append(f"kp:{kp.get('id')}")
    out = []
    for a in sorted(used):
        rec = idx.get(a) or {}
        out.append({"anchor": a, "kind": rec.get("kind"), "page": rec.get("page"),
                    "sid": rec.get("sid"), "resolved": a in idx,
                    "excerpt": N.norm_ws(rec.get("text") or "")[:160],
                    "used_by": used[a][:8]})
    return out, idx


def main(argv=None):
    ap = argparse.ArgumentParser(description="组装 result.json 与笔记工件")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--out", default="/app/output")
    ap.add_argument("--case", default="", help="case.json 路径（默认从 paper.json 里的 case 读）")
    ap.add_argument("--paper", default="")
    ap.add_argument("--notes", default="")
    args = ap.parse_args(argv)
    os.makedirs(args.out, exist_ok=True)
    paper_path = args.paper or os.path.join(args.work, "paper.json")
    notes_path = args.notes or os.path.join(args.work, "notes.json")
    paper = N.load_json(paper_path)
    notes = N.load_json(notes_path) or {}
    case = N.load_json(args.case) if args.case else {}
    if not case and paper:
        case = paper.get("case") or {}
    verification = N.load_json(os.path.join(args.work, "verification.json")) or {}
    # 允许"无法生成笔记"的诚实失败结果：不编造内容，只把原因、证据与可人工接管位置写清楚
    notes_missing = not notes
    if notes_missing:
        notes = {
            "schema": "paper-notes/notes/v1",
            "case_id": (case.get("case_id") or (paper or {}).get("case", {}).get("case_id")),
            "doc": {"title": (paper or {}).get("meta", {}).get("title")},
            "section_notes": [], "paper_card": {}, "knowledge_points": [],
            "limitations_of_notes": ["未生成笔记：解析阶段没有拿到可用正文，未做任何内容推断"],
            "uncertainties": [{"kind": "no_notes",
                               "item": "notes.json 缺失",
                               "detail": (paper or {}).get("status_reason") or "解析失败，无法写作笔记"}],
            "contract_notes": {},
            "status": "failed",
            "status_reason": (paper or {}).get("status_reason")
                             or "解析阶段没有产出可用正文，因此没有生成笔记；未编造内容",
        }
        log("notes.json 缺失：输出诚实失败结果（不编造内容）")
    case_id = (case.get("case_id") or (paper or {}).get("case", {}).get("case_id")
               or notes.get("case_id") or "UNKNOWN")
    contract = (case.get("output_contract") or {}) if isinstance(case, dict) else {}
    fields = contract.get("fields") if isinstance(contract, dict) else None
    if not fields:
        fields = ["section_notes", "paper_card", "knowledge_points", "anchors", "answer",
                  "verification", "status"]

    # ---- 生成各语义块
    anchors, idx = build_anchors_index(paper, notes)
    answer = build_answer(paper, notes, verification)
    outline = [{"sid": s["sid"], "title": s["title"], "level": s["level"],
                "role": s.get("role_effective") or s.get("role"),
                "page_start": s["page_start"], "page_end": s["page_end"],
                "n_paras": len(s.get("para_ids") or []),
                "notes_covered": any(sn.get("sid") == s["sid"]
                                     for sn in notes.get("section_notes") or [])}
               for s in (paper or {}).get("sections") or []]
    display_items = {
        "figures": (paper or {}).get("figures") or [],
        "tables": (paper or {}).get("tables") or [],
        "equations": (paper or {}).get("equations") or [],
    }
    status_block = {
        "status": notes.get("status") or ("partial" if verification.get("status") != "pass" else "success"),
        "status_reason": notes.get("status_reason") or "",
        "verification_status": verification.get("status"),
        "blocking_failures": verification.get("blocking_failures") or [],
        "major_failures": verification.get("major_failures") or [],
        "manual_review_required": [h.get("item") for h in verification.get("human_review") or []],
    }
    sources = {
        "input_files": (paper or {}).get("source", {}).get("materials") or [],
        "primary": (paper or {}).get("source", {}).get("path"),
        "sha256": (paper or {}).get("source", {}).get("sha256"),
        "pages": (paper or {}).get("source", {}).get("pages"),
        "backend": (paper or {}).get("source", {}).get("backend"),
        "layout": (paper or {}).get("source", {}).get("layout"),
        "task_source": "case.json / task.md" if case else "paper.json",
    }
    # 把"接下来该做什么 / 谁接手"汇总成可执行清单，而不是散在 uncertainties 里
    nxt = []
    for a in (paper or {}).get("next_actions") or []:
        nxt.append({"source": "parse", "action": str(a)})
    for a in verification.get("advice") or []:
        if verification.get("status") != "pass":
            nxt.append({"source": f"verify:{a.get('check')}", "action": str(a.get("fix"))})
    for u in notes.get("uncertainties") or []:
        if u.get("kind") in ("not_reported", "ambiguous", "conflict", "other"):
            nxt.append({"source": "notes", "action": f"人工确认「{u.get('item')}」：{u.get('detail')}"})
    if notes.get("status") in ("partial", "failed"):
        nxt.append({"source": "status", "action": f"状态为 {notes.get('status')}："
                                                    f"{notes.get('status_reason') or '未写原因'}"})
    human_review = [h.get("item") for h in verification.get("human_review") or []]
    if not human_review:
        human_review = [
            "概括是否准确、断言强度是否与原文一致（机器只判锚点/引文/数字，不判语义）",
            "limitations/preconditions 是否确为作者所述，而非笔记作者推测",
            "中文释义与原文 quote 是否语义等价",
        ]
    handoff = {
        "status": {"success": "complete", "partial": "partial"}.get(notes.get("status") or "", "blocked"),
        "verification_status": verification.get("status"),
        "next_suggestion": (next((a["action"] for a in nxt
                                   if a["source"] in ("parse", "status") or a["source"].startswith("verify")), None)
                            or ("无阻塞项：可直接把 result.json 交给下游使用；语义准确性按 human_review 抽检")),
        "next_agent_hint": ("先读 digest.md 了解结构，再按 resources/note_template.json 写 notes.json；"
                            "锚点只能取自 paper.json；补完就跑 verify_notes.py，不要等全写完"),
        "for_human": human_review,
        "takeover": {
            "reason": (paper or {}).get("status_reason") or notes.get("status_reason") or "",
            "where": "见 uncertainties 与 verify_report.md 的失败明细",
            "files": ["paper.json", "verification.json", "verify_report.md", "full.md", "anchors.csv"],
        },
    }
    srcmap = {
        "section_notes": notes.get("section_notes"),
        "paper_card": notes.get("paper_card"),
        "knowledge_points": notes.get("knowledge_points"),
        "anchors": anchors,
        "answer": answer,
        "verification": verification,
        "status_block": status_block,
        "next_actions": nxt,
        "handoff": handoff,
        "claims": [
            {"claim_id": c.get("id"), "section": sn.get("sid"), "section_title": sn.get("title"),
             "text": c.get("text"), "type": c.get("type"), "anchors": c.get("anchors") or [],
             "quote": c.get("quote") or "", "numbers": c.get("numbers") or []}
            for sn in (notes.get("section_notes") or []) for c in (sn.get("claims") or [])
        ],
        "summary": {
            "one_sentence": (notes.get("doc") or {}).get("one_sentence") or "",
            "title": (paper or {}).get("meta", {}).get("title"),
            "main_findings": [x.get("value") for x in
                              ((notes.get("paper_card") or {}).get("main_findings") or [])
                              if isinstance(x, dict)],
            "sections": [{"sid": sn.get("sid"), "title": sn.get("title"),
                          "purpose": sn.get("purpose")}
                         for sn in (notes.get("section_notes") or [])],
            "abstract_anchors": ((paper or {}).get("abstract") or {}).get("pid"),
        },
        "uncertainties": (notes.get("uncertainties") or []) + [
            {"kind": "parse:" + str(u.get("kind")), "item": "解析", "detail": str(u.get("reason") or u)}
            for u in (paper or {}).get("uncertainties") or []],
        "limitations_of_notes": notes.get("limitations_of_notes") or [],
        "outline": outline,
        "display_items": display_items,
        "references": (paper or {}).get("references"),
        "change_log": [
            {"step": "parse", "what": "版面解析 → 章节树/段落单元/图表公式/参考文献",
             "evidence": "paper.json, digest.md, full.md"},
            {"step": "note", "what": "按章节写结构化笔记与论文卡片、知识点",
             "evidence": "notes.json"},
            {"step": "verify", "what": "机械核验锚点/引文/数字/覆盖/字段",
             "evidence": "verification.json, verify_report.md"},
            {"step": "assemble", "what": "按 output_contract 组装 result.json 与可复用工件",
             "evidence": "result.json, result.md, knowledge_points.jsonl"},
        ],
        "case_id": case_id,
    }

    result = {
        "schema": SCHEMA,
        "case_id": case_id,
        "task": (paper or {}).get("task") or case.get("task") or "",
        "status": status_block["status"],
        "status_reason": status_block["status_reason"],
        "confidence": {
            "overall": (verification.get("metrics") or {}).get("V06.fidelity_rate", 0) * 0.5
                        + (verification.get("metrics") or {}).get("V05.resolution_rate", 0) * 0.5,
            "notes_verified": verification.get("status") == "pass",
            "parse_backend": sources.get("backend"),
            "method": "锚点解析率与引文保真率的均值；不是模型自评",
        },
        "sources": sources,
        "output_contract": contract or {"fields": fields},
        "contract_mapping": {},
        "verification": verification,
        "uncertainties": srcmap["uncertainties"],
        "limitations_of_notes": srcmap["limitations_of_notes"],
        "change_log": srcmap["change_log"],
        "next_actions": srcmap["next_actions"],
        "handoff": srcmap["handoff"],
        "section_notes": notes.get("section_notes") or [],
        "paper_card": notes.get("paper_card") or {},
        "knowledge_points": notes.get("knowledge_points") or [],
        "anchors": anchors,
        "outline": outline,
        "display_items": display_items,
        "references": srcmap["references"],
        "answer": answer,
    }
    # ---- 合同字段逐个落位
    for f in fields:
        key, desc = classify(f)
        nf = str(f)
        if key == "status_block":
            # 合同里叫 status 的字段要的是"状态字符串"，不是整个状态块
            result[nf] = status_block["status"]
            result["contract_mapping"][nf] = {
                "source": "notes.status", "meaning": desc, "satisfied": True,
                "evidence": "详细状态（核验结论、阻塞项、需人工确认项）见 status_block",
            }
        elif key == "case_id":
            result[nf] = case_id
            result["contract_mapping"][nf] = {"source": "case_id", "meaning": desc, "satisfied": True}
        elif key and key in srcmap and srcmap[key] is not None:
            result[nf] = srcmap[key]
            result["contract_mapping"][nf] = {
                "source": key, "meaning": desc,
                "satisfied": True, "evidence": "notes.json 对应块；锚点见 anchors",
            }
        else:
            # 不认识：给结构化占位 + 明确说明，而不是静默留空
            result[nf] = {
                "_unmapped": True,
                "why": "case.json 声明的字段名不在本 Skill 的语义映射表中",
                "attempted_from": "notes.json / paper.json",
                "nearest_fields": list(RESERVED_KEYS)[:8],
            }
            result["contract_mapping"][nf] = {
                "source": None, "meaning": None, "satisfied": False,
                "reason": f"字段 {nf} 无法确定对应关系；已在 result 中给出明确说明，"
                          f"完整笔记见 section_notes/paper_card/knowledge_points/answer",
            }
    # ---- 写工件
    N.dump_json(os.path.join(args.out, "result.json"), result)
    with open(os.path.join(args.out, "result.md"), "w", encoding="utf-8") as fh:
        fh.write(answer)
    with open(os.path.join(args.out, "notes.md"), "w", encoding="utf-8") as fh:
        fh.write(answer)
    N.dump_json(os.path.join(args.out, "paper_card.json"), {
        "case_id": case_id, "title": (paper or {}).get("meta", {}).get("title"),
        "card": notes.get("paper_card") or {},
        "field_dictionary": "见 resources/field_dictionary.json",
    })
    with open(os.path.join(args.out, "knowledge_points.jsonl"), "w", encoding="utf-8") as fh:
        for kp in notes.get("knowledge_points") or []:
            fh.write(json.dumps({"case_id": case_id, **kp}, ensure_ascii=False) + "\n")
    for src_name, dst_name in (("anchor_index.csv", "anchors.csv"),):
        pass
    # anchors.csv：优先用 parse 的，缺失则由索引重建
    src_csv = os.path.join(args.work, "anchors.csv")
    if os.path.isfile(src_csv):
        shutil.copyfile(src_csv, os.path.join(args.out, "anchors.csv"))
    else:
        import csv as _csv
        with open(os.path.join(args.out, "anchors.csv"), "w", encoding="utf-8", newline="") as fh:
            w = _csv.writer(fh)
            w.writerow(["anchor", "kind", "page", "sid", "resolved", "excerpt"])
            for a in anchors:
                w.writerow([a["anchor"], a["kind"], a["page"], a["sid"], a["resolved"],
                            a["excerpt"][:80]])
    for name in ("verification.json", "verify_report.md", "digest.md", "full.md",
                 "parse_summary.json"):
        p = os.path.join(args.work, name)
        if os.path.isfile(p):
            shutil.copyfile(p, os.path.join(args.out, name))
    # ---- 产物清单
    arts = []
    for name in sorted(os.listdir(args.out)):
        p = os.path.join(args.out, name)
        if os.path.isfile(p) and name != "artifacts_manifest.json":
            arts.append({"path": name, "bytes": os.path.getsize(p), "sha256": sha256(p)})
    manifest = {
        "schema": "paper-notes/artifacts/v1",
        "case_id": case_id,
        "generated_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds"),
        "result_status": result["status"],
        "verification_status": verification.get("status"),
        "anchors_total": len(anchors),
        "anchors_resolved": sum(1 for a in anchors if a["resolved"]),
        "contract_fields": fields,
        "artifacts": arts,
        "entrypoint": "result.json",
        "note": "所有文本工件均为 UTF-8；result.json 是唯一机器入口，其余为可复用/可核验副本",
    }
    N.dump_json(os.path.join(args.out, "artifacts_manifest.json"), manifest)
    summary = {
        "status": result["status"], "case_id": case_id,
        "verification": verification.get("status"),
        "contract_fields": fields,
        "contract_satisfied": sum(1 for v in result["contract_mapping"].values() if v.get("satisfied")),
        "anchors": len(anchors), "anchors_resolved": manifest["anchors_resolved"],
        "artifacts": len(arts) + 1, "out": os.path.abspath(args.out),
    }
    print(json.dumps(summary, ensure_ascii=False))
    log(f"result.json written: status={result['status']} "
        f"contract={summary['contract_satisfied']}/{len(fields)} anchors={len(anchors)}")
    return 0 if result["status"] in ("success", "partial") else 2


if __name__ == "__main__":
    sys.exit(main())
