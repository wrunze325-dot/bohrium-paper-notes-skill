#!/usr/bin/env python3
"""verify_notes.py — 对 notes.json 做机械核验：锚点能不能落地、引文是不是原文、数字有没有出处、
章节是否对齐、论文卡片字段是否齐备、知识点是否重复/冲突。

设计原则：
  * 只判定"能被机器判定"的东西（锚点存在性、子串匹配、数字出现、字段齐备、去重）。
  * 需要人来判断的（概括是否准确、章节标题语义是否等价、译文之外的解释）写进 human_review，
    不冒充机器结论。
  * 每条检查都有 severity：blocking（必须修）> major（应修）> minor（提示）。
  * 输出 verification.json（机器用）与 verify_report.md（人读），退出码 0=pass 1=partial 2=fail。

用法：
  python3 verify_notes.py --work /app/work                 # 读 paper.json + notes.json
  python3 verify_notes.py --work /app/work --json          # stdout 只打 JSON 摘要
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys

import notelib as N

SCHEMA = "paper-notes/verification/v1"
CLAIM_TYPES = {"finding", "method", "assumption", "limitation", "definition", "result", "background"}
KP_TYPES = {"concept", "variable", "method", "metric", "finding", "assumption", "term", "dataset"}
CARD_REQUIRED = ["research_question", "data", "method", "main_findings",
                 "limitations", "preconditions", "contributions"]
CARD_STATUS = {"reported", "partial", "not_reported"}
STATUS_VALUES = {"success", "partial", "failed"}


def log(msg):
    sys.stderr.write(f"[verify] {msg}\n")


class Check:
    def __init__(self, cid, name, severity, desc=""):
        self.cid, self.name, self.severity, self.desc = cid, name, severity, desc
        self.ok = True
        self.detail = ""
        self.failed = []
        self.metric = None

    def fail(self, msg, items=None):
        self.ok = False
        if items:
            for it in items[:20]:
                self.failed.append(it)
        self.detail = (self.detail + "; " if self.detail else "") + msg

    def note(self, msg):
        self.detail = (self.detail + "; " if self.detail else "") + msg

    def as_dict(self):
        return {"id": self.cid, "name": self.name, "severity": self.severity,
                "ok": self.ok, "detail": self.detail, "failed": self.failed,
                "metric": self.metric, "desc": self.desc}


def gather_anchor_refs(notes):
    """收集笔记里所有锚点引用：(where, anchors, quote, text_with_numbers)。"""
    refs = []

    def add(where, obj, text):
        anchors = obj.get("anchors") or []
        if isinstance(anchors, str):
            anchors = [anchors]
        declared = obj.get("numbers") or []
        if isinstance(declared, str):
            declared = [declared]
        refs.append({"where": where, "anchors": [a for a in anchors if isinstance(a, str)],
                     "quote": (obj.get("quote") or ""), "text": text or "",
                     "declared_numbers": [str(x) for x in declared]})

    for sn in notes.get("section_notes") or []:
        sid = sn.get("sid") or "?"
        add(f"section:{sid}", sn, " ".join([sn.get("purpose") or ""] + (sn.get("points") or [])))
        for c in sn.get("claims") or []:
            add(f"claim:{c.get('id') or sid}", c, c.get("text") or "")
    card = notes.get("paper_card") or {}
    for field, val in card.items():
        vals = val if isinstance(val, list) else [val]
        for i, v in enumerate(vals):
            if isinstance(v, dict):
                add(f"card:{field}[{i}]", v, " ".join(
                    str(v.get(k, "")) for k in ("value", "text", "note")))
    for kp in notes.get("knowledge_points") or []:
        add(f"kp:{kp.get('id') or kp.get('term') or '?'}", kp,
            " ".join([kp.get("term") or "", kp.get("definition") or ""]))
    return refs


def run(work, paper_path=None, notes_path=None, min_kp=10, min_findings=2):
    paper_path = paper_path or os.path.join(work, "paper.json")
    notes_path = notes_path or os.path.join(work, "notes.json")
    checks = []
    paper = N.load_json(paper_path)
    notes = N.load_json(notes_path)
    generated = dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")

    v01 = Check("V01", "notes.json 可解析且顶层结构齐备", "blocking",
                "JSON valid; keys: schema, case_id, section_notes, paper_card, knowledge_points, status")
    if not isinstance(notes, dict):
        v01.fail(f"notes.json 缺失或不是对象: {notes_path}")
        checks.append(v01)
        return finish(paper, notes, checks, generated, notes_path, work)
    for k in ("case_id", "section_notes", "paper_card", "knowledge_points", "status"):
        if k not in notes:
            v01.fail(f"缺少顶层字段 {k}")
    if not isinstance(notes.get("section_notes"), list) or not notes.get("section_notes"):
        v01.fail("section_notes 必须是非空数组")
    if not isinstance(notes.get("paper_card"), dict):
        v01.fail("paper_card 必须是对象")
    if not isinstance(notes.get("knowledge_points"), list):
        v01.fail("knowledge_points 必须是数组")
    if notes.get("status") not in STATUS_VALUES:
        v01.fail(f"status 必须是 {sorted(STATUS_VALUES)} 之一，实际={notes.get('status')!r}")
    checks.append(v01)
    if not paper:
        checks.append(Check("V00", "paper.json 存在", "blocking", "先跑 parse_paper.py").as_dict())
        return finish(paper, notes, checks, generated, notes_path, work)

    idx = N.anchor_index(paper)
    by_sid = N.section_lookup(paper)
    order = N.paper_order(paper)
    case = paper.get("case") or {}

    # V02 case_id
    v02 = Check("V02", "case_id 与输入一致", "blocking",
                "notes.case_id 必须等于 case.json 的 case_id；缺失时用 paper.case.case_id 兜底但要说明")
    want = str(case.get("case_id") or "").strip()
    got = str(notes.get("case_id") or "").strip()
    if want and got != want:
        v02.fail(f"case_id 不一致: notes={got!r} case={want!r}")
    elif not got:
        v02.fail("notes.case_id 为空")
    checks.append(v02)

    # 章节覆盖（参考文献/致谢/附录不强制单独成条，但计入覆盖率）
    NON_NOTE_ROLES = ("references", "acknowledge", "appendix")
    body_sids = [s["sid"] for s in paper.get("sections") or []
                 if any(p["sid"] == s["sid"] and p["kind"] in ("body", "caption")
                        for p in paper.get("paragraphs") or [])
                 and N.effective_role(paper, s["sid"]) not in NON_NOTE_ROLES]
    core_roles = {}
    for s in paper.get("sections") or []:
        r = N.effective_role(paper, s["sid"])
        has_body = any(p["sid"] == s["sid"] and p["kind"] in ("body", "caption")
                       for p in paper.get("paragraphs") or [])
        if r in ("abstract", "intro", "method", "result", "discussion", "conclusion"):
            prev = core_roles.get(r)
            # 同一角色有多个章节时，优先取真正含正文的那一个（如 6 Results 可能只有标题）
            if prev is None or (has_body and not prev[1]):
                core_roles[r] = (s["sid"], has_body)
    core_roles = {r: v[0] for r, v in core_roles.items()}
    noted = [sn.get("sid") for sn in notes.get("section_notes") or [] if sn.get("sid")]
    v03 = Check("V03", "覆盖论文自己的章节", "blocking",
                "含正文的章节都要有一条 section_note；核心角色（摘要/引言/方法/结果/结论）单列覆盖率")
    miss = [sid for sid in body_sids if sid not in noted]
    core_miss = [r for r, sid in core_roles.items() if sid not in noted]
    total_body = max(1, len(body_sids))
    v03.metric = {"all_coverage": round((len(body_sids) - len(miss)) / total_body, 4),
                  "core_coverage": round((len(core_roles) - len(core_miss)) / max(1, len(core_roles)), 4),
                  "missing": miss[:20], "core_missing": core_miss}
    if core_miss:
        v03.fail(f"核心章节缺笔记: {core_miss}")
    if len(miss) > max(2, 0.25 * len(body_sids)):
        v03.fail(f"章节覆盖不足，缺 {len(miss)}/{len(body_sids)}: {miss[:12]}")
    elif miss:
        v03.note(f"次要章节未单独成条（可接受）: {miss[:12]}")
    # 核心角色覆盖率作为加分项：角色识别本身是启发式，覆盖率低只在明显缺失时升级为失败
    if core_roles and v03.metric["core_coverage"] < 0.5:
        v03.fail(f"核心章节（摘要/引言/方法/结果/结论）覆盖率仅 "
                 f"{v03.metric['core_coverage']}，缺失 {core_miss}")
    elif core_miss:
        v03.note(f"核心角色未单独成条（角色识别为启发式，可接受）: {core_miss}"[:200])
    checks.append(v03)

    # 章节对齐与顺序
    v04 = Check("V04", "section_note 与论文章节对齐、顺序一致", "major",
                "sid 必须存在；title 与原文标题规范化后一致；顺序与原文递增")
    bad_sid, bad_title, last = [], [], -1
    out_of_order = []
    for sn in notes.get("section_notes") or []:
        sid = sn.get("sid")
        if sid not in by_sid:
            bad_sid.append(sid)
            continue
        want_title = N.norm_text(by_sid[sid]["title"])
        got_title = N.norm_text(sn.get("title") or "")
        if got_title and got_title != want_title:
            # 允许去掉编号前缀后一致
            strip = lambda t: re.sub(r"^\d+(\.\d+)*\s*", "", t).strip()
            if strip(got_title) != strip(want_title):
                bad_title.append({"sid": sid, "notes": sn.get("title"), "paper": by_sid[sid]["title"]})
        pos = order.get(sid, -1)
        if pos < last:
            out_of_order.append(sid)
        last = max(last, pos)
        role = sn.get("role")
        if role and role not in ("other",) and role != N.effective_role(paper, sid):
            sn["_role_mismatch"] = f"{role} != paper:{N.effective_role(paper, sid)}"
    v04.metric = {"unknown_sid": len(bad_sid), "title_mismatch": len(bad_title),
                  "out_of_order": len(out_of_order)}
    if bad_sid:
        v04.fail(f"引用了不存在的 sid: {bad_sid[:10]}")
    if bad_title:
        v04.fail(f"{len(bad_title)} 条章节标题与原文不一致", [f"{d['sid']}: {d['notes']} != {d['paper']}" for d in bad_title])
    if out_of_order:
        v04.fail(f"章节顺序与原文不一致: {out_of_order[:10]}")
    checks.append(v04)

    # 锚点解析
    refs = gather_anchor_refs(notes)
    all_anchors = [a for r in refs for a in r["anchors"]]
    uniq = sorted(set(all_anchors))
    unresolved = [a for a in uniq if a not in idx]
    v05 = Check("V05", "所有锚点都能在 paper.json 中落地", "blocking",
                "pid(p001…)/f1/t1/e1/S-id 必须来自 parse_paper.py 的真实锚点，不得自造")
    v05.metric = {"anchors_total": len(uniq), "resolved": len(uniq) - len(unresolved),
                  "resolution_rate": round((len(uniq) - len(unresolved)) / max(1, len(uniq)), 4)}
    if unresolved:
        v05.fail(f"{len(unresolved)} 个锚点不存在: {unresolved[:15]}")
    checks.append(v05)

    # 引文保真
    v06 = Check("V06", "quote 是锚定段落里的原文子串", "blocking",
                "exact=规范化后子串命中；loose=去非字母数字后命中（容忍 PDF 丢空格/连字符）；fail=编造或改写")
    total_q = exact = loose = 0
    qfail, qshort = [], []
    for r in refs:
        q = r["quote"]
        if not q:
            continue
        total_q += 1
        texts = N.text_of_anchors(idx, r["anchors"])
        if not r["anchors"]:
            qfail.append({"where": r["where"], "why": "有 quote 无锚点"})
            continue
        if N.cjk_ratio(q) > 0.5 and N.cjk_ratio(" ".join(texts)) < 0.3:
            # 中文释义而非原文引文：不判编造，转人工
            loose += 1
            continue
        m = N.match_quote(q, texts)
        if m == "exact":
            exact += 1
        elif m == "loose":
            loose += 1
        elif m == "too_short":
            qshort.append({"where": r["where"], "quote": q[:60]})
        else:
            qfail.append({"where": r["where"], "quote": q[:90]})
    v06.metric = {"quotes": total_q, "exact": exact, "loose": loose,
                  "fidelity_rate": round((exact + loose) / max(1, total_q), 4),
                  "short": len(qshort)}
    if qfail:
        v06.fail(f"{len(qfail)} 条 quote 与锚定段落不一致（疑似改写/编造）",
                 [f"{d['where']}: {d.get('quote') or d.get('why')}" for d in qfail])
    if qshort:
        v06.note(f"{len(qshort)} 条 quote 过短(<12字符)，核验强度不足")
    checks.append(v06)

    # 数字保真（量级单位/万/亿/上标指数已归一：4.5 million == 450万 == 4.5e6）
    v07 = Check("V07", "笔记里的数字都能在出处找到", "major",
                "claim/card/kp 内数值必须出现在其锚定段落；锚定段落没有但全文有=锚点过窄(minor)；全文没有=疑似编造"
                "（量级单位与中文万/亿、上标指数按数值归一后比较）")
    paper_vals = N.numeric_values(" ".join(p["text"] for p in paper.get("paragraphs") or []))
    num_total = num_ok = num_wide = 0
    num_bad, num_wide_items = [], []
    for r in refs:
        toks = N.numeric_tokens(r["text"])
        # 声明的 numbers 字段同样要能回到出处（否则"写了数字但没证据"）
        for d in r.get("declared_numbers") or []:
            toks.extend(N.numeric_tokens(d))
        if not toks:
            continue
        anchors_text = " ".join(N.text_of_anchors(idx, r["anchors"]))
        have = N.numeric_values(anchors_text)
        for disp, val in toks:
            v = round(val, 12)
            num_total += 1
            if v in have:
                num_ok += 1
            elif v in paper_vals:
                num_wide += 1
                num_wide_items.append({"where": r["where"], "number": disp})
            else:
                # 量级写法差异（笔记写 4.5、原文写 4.5 million）：再看数字串是否原样出现在锚定段落
                digits = re.findall(r"\d+(?:\.\d+)?", disp.replace(",", ""))
                if digits and any(re.search(r"(?<![\d.])" + re.escape(dg) + r"(?![\d])",
                                            anchors_text.replace(",", "")) for dg in digits):
                    num_ok += 1
                else:
                    num_bad.append({"where": r["where"], "number": disp})
    v07.metric = {"numbers": num_total, "in_anchor": num_ok, "in_paper_only": num_wide,
                  "missing": len(num_bad),
                  "fidelity_rate": round((num_ok + num_wide) / max(1, num_total), 4)}
    if num_bad:
        v07.fail(f"{len(num_bad)} 个数字在原文中找不到（疑似编造或换算错误）",
                 [f"{d['where']}: {d['number']}" for d in num_bad])
    if num_wide:
        v07.note(f"{num_wide} 个数字只在全文出现、不在锚定段落内（建议扩锚点）")
    checks.append(v07)

    # 论文卡片
    v08 = Check("V08", "论文卡片字段齐备且状态明确", "blocking",
                "research_question/data/method/main_findings/limitations/preconditions/contributions 逐项"
                "给出 status=reported|partial|not_reported；not_reported 必须写原因")
    card = notes.get("paper_card") or {}
    filled = 0
    card_problems = []
    for f in CARD_REQUIRED:
        if f not in card:
            card_problems.append({"field": f, "problem": "missing"})
            continue
        val = card[f]
        vals = val if isinstance(val, list) else [val]
        if not vals:
            card_problems.append({"field": f, "problem": "empty"})
            continue
        ok_any = False
        for v in vals:
            if not isinstance(v, dict):
                card_problems.append({"field": f, "problem": "条目必须是对象{value,status,anchors}"})
                continue
            status = v.get("status")
            if status not in CARD_STATUS:
                card_problems.append({"field": f, "problem": f"status 非法: {status!r}"})
                continue
            if status == "not_reported":
                if not (v.get("why") or v.get("note")):
                    card_problems.append({"field": f, "problem": "not_reported 未写原因"})
                    continue
                ok_any = True
            else:
                if not str(v.get("value") or "").strip():
                    card_problems.append({"field": f, "problem": "reported 但 value 为空"})
                    continue
                if not (v.get("anchors") or []):
                    card_problems.append({"field": f, "problem": "reported 但无锚点"})
                    continue
                ok_any = True
        if ok_any:
            filled += 1
    findings = card.get("main_findings") or []
    findings = findings if isinstance(findings, list) else [findings]
    v08.metric = {"fields_filled": filled, "fields_required": len(CARD_REQUIRED),
                  "completeness": round(filled / len(CARD_REQUIRED), 4),
                  "findings": len(findings)}
    if card_problems:
        v08.fail(f"{len(card_problems)} 处卡片字段问题",
                 [f"{d['field']}: {d['problem']}" for d in card_problems])
    if len(findings) < min_findings:
        v08.fail(f"main_findings 至少 {min_findings} 条，实际 {len(findings)}")
    checks.append(v08)

    # 知识点
    v09 = Check("V09", "知识点可检索、去重、不互相打架", "major",
                "数量≥阈值；term 唯一（loose 归一）；id 唯一；每条≥1 个可解析锚点；aliases 不与其他 term 冲突")
    kps = notes.get("knowledge_points") or []
    v09.metric = {"count": len(kps), "min": min_kp, "dup_terms": 0, "dup_ids": 0,
                  "no_anchor": 0, "alias_conflict": 0}
    terms, ids = {}, {}
    dup_terms, dup_ids, no_anchor, alias_conf = [], [], [], []
    for kp in kps:
        term = N.loose_key(kp.get("term") or "")
        kid = kp.get("id") or ""
        if not term:
            no_anchor.append({"id": kid, "why": "term 为空"})
            continue
        if term in terms:
            dup_terms.append({"term": kp.get("term"), "with": terms[term]})
        else:
            terms[term] = kp.get("term")
        if kid:
            if kid in ids:
                dup_ids.append(kid)
            ids[kid] = True
        anchors = kp.get("anchors") or []
        if not anchors or any(a not in idx for a in anchors):
            no_anchor.append({"id": kid, "term": kp.get("term"), "anchors": anchors})
        if not str(kp.get("definition") or "").strip():
            no_anchor.append({"id": kid, "term": kp.get("term"), "why": "definition 为空"})
    # aliases 冲突：某条的 alias 恰好是另一条的 term
    for kp in kps:
        for al in kp.get("aliases") or []:
            k = N.loose_key(al)
            if k in terms and k != N.loose_key(kp.get("term") or ""):
                alias_conf.append({"alias": al, "of": kp.get("term"), "conflicts_with": terms[k]})
    v09.metric.update({"dup_terms": len(dup_terms), "dup_ids": len(dup_ids),
                       "no_anchor": len(no_anchor), "alias_conflict": len(alias_conf),
                       "unique_terms": len(terms)})
    if len(kps) < min_kp:
        v09.fail(f"知识点 {len(kps)} 条 < 最低 {min_kp} 条")
    if dup_terms:
        v09.fail(f"{len(dup_terms)} 组重复 term", [str(d) for d in dup_terms])
    if dup_ids:
        v09.fail(f"重复知识点 id: {sorted(set(dup_ids))[:10]}")
    if no_anchor:
        v09.fail(f"{len(no_anchor)} 条知识点缺锚点/定义", [str(d) for d in no_anchor])
    if alias_conf:
        v09.fail(f"{len(alias_conf)} 处别名与 term 冲突", [str(d) for d in alias_conf])
    checks.append(v09)

    # 章节笔记结构
    v10 = Check("V10", "章节笔记结构完整（目的/要点/论断）", "major",
                "每条 section_note 有 purpose；方法/结果类章节至少 1 条带锚点的 claim；要点数 1..8")
    struct_bad, no_claims = [], []
    for sn in notes.get("section_notes") or []:
        sid = sn.get("sid")
        if not str(sn.get("purpose") or "").strip():
            struct_bad.append({"sid": sid, "why": "purpose 空"})
        pts = sn.get("points") or []
        if isinstance(pts, str):
            pts = [pts]
        if len(pts) > 8:
            struct_bad.append({"sid": sid, "why": f"points 过多 {len(pts)}"})
        claims = sn.get("claims") or []
        role = N.effective_role(paper, sid) if sid in by_sid else "other"
        if role in ("method", "result") and not claims:
            no_claims.append({"sid": sid, "role": role})
    v10.metric = {"structure_issues": len(struct_bad), "sections_without_claims": len(no_claims)}
    if struct_bad:
        v10.fail(f"{len(struct_bad)} 处结构问题", [f"{d['sid']}: {d['why']}" for d in struct_bad])
    if no_claims:
        v10.note(f"方法/结果章节缺 claim（建议补）: {[d['sid'] for d in no_claims][:10]}")
    checks.append(v10)

    # 论断必须有锚点
    v11 = Check("V11", "每条 claim 都有锚点", "blocking",
                "claim 无 anchors 视为不可复核；claim.type 必须在允许集合内")
    bare, badtype = [], []
    for sn in notes.get("section_notes") or []:
        for c in sn.get("claims") or []:
            if not (c.get("anchors") or []):
                bare.append({"sid": sn.get("sid"), "claim": (c.get("text") or "")[:60]})
            if c.get("type") not in CLAIM_TYPES:
                badtype.append({"sid": sn.get("sid"), "type": c.get("type")})
    v11.metric = {"claims_without_anchor": len(bare), "bad_types": len(badtype)}
    if bare:
        v11.fail(f"{len(bare)} 条 claim 无锚点", [f"{d['sid']}: {d['claim']}" for d in bare])
    if badtype:
        v11.fail(f"claim.type 非法: {badtype[:8]}")
    checks.append(v11)

    # 状态诚实性
    v12 = Check("V12", "运行状态与实际完成度一致", "major",
                "status=success 时章节覆盖率与锚点解析率必须高；否则应写 partial/failed 并说明")
    all_cov = (v03.metric or {}).get("all_coverage", 0)
    anchor_rate = (v05.metric or {}).get("resolution_rate", 0)
    st = notes.get("status")
    v12.metric = {"status": st, "all_coverage": all_cov, "anchor_resolution": anchor_rate}
    if st == "success" and (all_cov < 0.9 or anchor_rate < 0.95):
        v12.fail(f"status=success 但章节覆盖={all_cov} 锚点解析={anchor_rate}，应如实降为 partial")
    if st in ("partial", "failed") and not str(notes.get("status_reason") or "").strip():
        v12.fail("partial/failed 必须写 status_reason")
    checks.append(v12)

    # 合同字段覆盖（若 case.json 声明了 output_contract）
    v13 = Check("V13", "覆盖 case.json 的 output_contract 字段", "major",
                "对每个声明字段给出组装来源；无法提供的字段必须写原因而不是留空")
    contract = (case.get("output_contract") or {})
    fields = contract.get("fields") if isinstance(contract, dict) else None
    mapping = notes.get("contract_notes") or {}
    v13.metric = {"fields": len(fields or [])}
    if fields:
        unknown = [f for f in fields if f not in mapping]
        if unknown:
            v13.note(f"未在 contract_notes 中说明的字段（assemble 会走默认映射）: {unknown[:10]}")
    checks.append(v13)

    # ---------- 红队第二轮补的 6 项（形式合规但内容空心的常见形态）----------
    import re as _re
    from collections import Counter as _Counter
    PLACEHOLDER_RE = _re.compile(r"<[^<>]{2,60}>|TODO[:：]?|REPLACE_ME|\bFILL\b|待填写|示例值")

    v14 = Check("V14", "没有残留的模板占位符", "blocking",
                "purpose/value/definition/quote 等字段里不得出现 <…>、TODO、待填写 等模板痕迹")
    ph_hits = []

    def _scan(obj, path):
        if isinstance(obj, str):
            if PLACEHOLDER_RE.search(obj):
                ph_hits.append({"path": path, "text": obj[:80]})
        elif isinstance(obj, dict):
            for k, v in obj.items():
                _scan(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _scan(v, f"{path}[{i}]")

    _scan(notes.get("section_notes") or [], "section_notes")
    _scan(notes.get("paper_card") or {}, "paper_card")
    _scan(notes.get("knowledge_points") or [], "knowledge_points")
    v14.metric = {"placeholder_hits": len(ph_hits)}
    if ph_hits:
        v14.fail(f"{len(ph_hits)} 处模板占位符未替换", [f"{h['path']}: {h['text']}" for h in ph_hits])
    checks.append(v14)

    v15 = Check("V15", "claim id 在章节内唯一", "blocking",
                "同一章节内 claim id 不得重复（跨章节同名是允许的写法，只作提示）")
    ids = {}
    dup_ids, cross = [], []
    for sn in notes.get("section_notes") or []:
        sid = sn.get("sid") or "?"
        local = set()
        for c in sn.get("claims") or []:
            cid = c.get("id")
            if not cid:
                continue
            if cid in local:
                dup_ids.append({"id": cid, "sid": sid})
            local.add(cid)
            if cid in ids:
                cross.append({"id": cid, "first": ids[cid], "again": sid})
            else:
                ids[cid] = sid
    v15.metric = {"claim_ids": len(ids), "duplicates_local": len(dup_ids),
                  "same_id_across_sections": len(cross)}
    if dup_ids:
        v15.fail(f"{len(dup_ids)} 个 claim id 在同一章节内重复",
                 [f"{d['sid']}: {d['id']}" for d in dup_ids])
    if cross:
        v15.note(f"{len(cross)} 个 id 在不同章节复用（可接受，建议加章节前缀）")
    checks.append(v15)

    v16 = Check("V16", "笔记自身局限已记录", "major",
                "limitations_of_notes 至少 1 条：评审需要知道这份笔记自己知道哪些没做到")
    lim = notes.get("limitations_of_notes") or []
    v16.metric = {"limits": len(lim)}
    if not lim:
        v16.fail("limitations_of_notes 为空")
    checks.append(v16)

    v17 = Check("V17", "论文卡片不自相矛盾", "major",
                "同一字段不得既 reported 又出现在 not_reported 里")
    card0 = notes.get("paper_card") or {}
    reported_fields = {k for k, v in card0.items()
                       if isinstance(v, dict) and v.get("status") == "reported"}
    reported_fields |= {k for k, v in card0.items() if isinstance(v, list) and any(
        isinstance(x, dict) and x.get("status") == "reported" for x in v)}
    conflicts = [it.get("field") for it in (card0.get("not_reported") or [])
                 if isinstance(it, dict) and it.get("field") in reported_fields]
    v17.metric = {"conflicts": len(conflicts)}
    if conflicts:
        v17.fail(f"卡片自相矛盾：{conflicts} 既 reported 又 not_reported")
    checks.append(v17)

    v18 = Check("V18", "引文长度可核对", "major",
                "quote 不得 >600 字符：过长的引文无法逐字核对，且掩盖真正被引用的那句")
    long_q = []
    for sn in notes.get("section_notes") or []:
        for c in sn.get("claims") or []:
            if len(c.get("quote") or "") > 600:
                long_q.append(f"{c.get('id') or sn.get('sid')}: {len(c.get('quote'))} 字符")
    v18.metric = {"overlong": len(long_q)}
    if long_q:
        v18.fail(f"{len(long_q)} 条 quote 超过 600 字符", long_q)
    checks.append(v18)

    v19 = Check("V19", "锚点不是集中在一个段落", "minor",
                "claim 数 ≥8 时，单个段落锚点占比 >60% 会让锚点退化成笼统出处")
    cnt = _Counter()
    n_claims = 0
    for sn in notes.get("section_notes") or []:
        for c in sn.get("claims") or []:
            n_claims += 1
            for a in c.get("anchors") or []:
                cnt[a] += 1
    top = cnt.most_common(1)[0] if cnt else (None, 0)
    share = round(top[1] / n_claims, 4) if n_claims else 0.0
    v19.metric = {"claims": n_claims, "top_anchor": top[0], "top_share": share}
    if n_claims >= 8 and share > 0.6:
        v19.note(f"锚点集中：{top[0]} 被 {top[1]}/{n_claims} 条 claim 引用（占比 {share}）")
    checks.append(v19)


    return finish(paper, notes, checks, generated, notes_path, work)


def finish(paper, notes, checks, generated, notes_path, work):
    cdicts = [c.as_dict() if isinstance(c, Check) else c for c in checks]
    blocking = [c for c in cdicts if c["severity"] == "blocking" and not c["ok"]]
    major = [c for c in cdicts if c["severity"] == "major" and not c["ok"]]
    status = "fail" if blocking else ("partial" if major else "pass")
    metrics = {}
    for c in cdicts:
        if isinstance(c.get("metric"), dict):
            for k, v in c["metric"].items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    metrics[f"{c['id']}.{k}"] = v
    human_review = [
        {"id": "H1", "item": "章节 purpose / points 是否准确概括了本节内容（非机器可判）"},
        {"id": "H2", "item": "claim 的表述是否比原文更强或更弱（断言强度、限定条件）"},
        {"id": "H3", "item": "中文释义型 quote 与原文是否语义等价（本工具只判原文子串）"},
        {"id": "H4", "item": "论文卡片 limitations/preconditions 是否确实由作者提出、而非笔记作者推测"},
        {"id": "H5", "item": "知识点之间的 related 关系是否合理（不做语义推断）"},
    ]
    machine = [
        {"id": c["id"], "name": c["name"], "desc": c["desc"]} for c in cdicts
        if c["id"] in ("V01", "V02", "V03", "V05", "V06", "V07", "V08", "V09",
                       "V11", "V12", "V14", "V15", "V16", "V17")
    ]
    verdict = {
        "schema": SCHEMA,
        "generated_at": generated,
        "case_id": (paper or {}).get("case", {}).get("case_id") if paper else None,
        "notes_path": os.path.abspath(notes_path),
        "status": status,
        "blocking_failures": [c["id"] + " " + c["name"] for c in blocking],
        "major_failures": [c["id"] + " " + c["name"] for c in major],
        "checks": cdicts,
        "metrics": metrics,
        "machine_decidable": machine,
        "human_review": human_review,
        "advice": advice_for(cdicts),
    }
    N.dump_json(os.path.join(work, "verification.json"), verdict)
    with open(os.path.join(work, "verify_report.md"), "w", encoding="utf-8") as fh:
        fh.write(render_md(verdict))
    return verdict, status


def advice_for(cdicts):
    fix = []
    for c in cdicts:
        if c["ok"]:
            continue
        tips = {
            "V01": "按 resources/note_template.json 补齐顶层字段后重跑。",
            "V02": "把 case_id 改成 case.json 里的值。",
            "V03": "给缺失章节各补一条 section_note（sid 用 digest.md 里的 S 编号）。",
            "V04": "sid 必须来自 paper.json；title 用原文标题；按原文顺序排列。",
            "V05": "只在 paper.json 的 paragraphs/figures/tables/equations 里取 anchor，不要自造。",
            "V06": "quote 改成锚定段落里的原文连续片段（≥12 字符，不要改写/拼接）。",
            "V07": "数字要么补出处锚点，要么删掉；原文没有的数字不要写。",
            "V08": "卡片字段给 status；确实没报告就 not_reported + why。",
            "V09": "知识点去重、每条给 term/definition/anchors；别名不要与其它 term 相同。",
            "V10": "补 purpose；方法/结果章节补 claim。",
            "V11": "每条 claim 加 anchors 和合法 type。",
            "V12": "如实写 status/status_reason。",
            "V13": "在 contract_notes 里说明合同字段的来源。",
            "V14": "删掉模板占位符，填真实内容（占位符说明只复制了模板）。",
            "V15": "claim id 在同一章节内唯一（建议 C1…Cn 或 章节-序号）。",
            "V16": "写清这份笔记自身的局限（哪些没读、哪些只能人工确认）。",
            "V17": "同一字段不要既 reported 又 not_reported。",
        }
        fix.append({"check": c["id"], "fix": tips.get(c["id"], "按检查项修复")})
    return fix


def render_md(v):
    L = []
    L.append(f"# 笔记核验报告 — {v.get('case_id')}")
    L.append("")
    L.append(f"- 结论：**{v['status']}**")
    L.append(f"- 时间：{v['generated_at']}")
    L.append("")
    L.append("## 检查项")
    L.append("")
    L.append("| 检查 | 级别 | 结果 | 指标 | 说明 |")
    L.append("|-|-|-|-|-|")
    for c in v["checks"]:
        mark = "PASS" if c["ok"] else "**FAIL**"
        metric = ""
        if isinstance(c.get("metric"), dict):
            metric = ", ".join(f"{k}={c['metric'][k]}" for k in list(c["metric"])[:3]
                               if isinstance(c["metric"][k], (int, float)))
        L.append(f"| {c['id']} {c['name']} | {c['severity']} | {mark} | {metric} | "
                 f"{(c.get('detail') or '').replace('|', '/')[:220]} |")
    L.append("")
    fail_items = [(c, c["failed"]) for c in v["checks"] if c["failed"]]
    if fail_items:
        L.append("## 未通过明细（前 20 条/项）")
        L.append("")
        for c, items in fail_items:
            L.append(f"### {c['id']} {c['name']}")
            for it in items[:20]:
                L.append(f"- {it}")
            L.append("")
    L.append("## 修改建议")
    L.append("")
    for a in v.get("advice") or []:
        L.append(f"- {a['check']}: {a['fix']}")
    L.append("")
    L.append("## 机器可判定 vs 必须人工确认")
    L.append("")
    L.append("机器可判定（本报告直接给结论）：")
    for m in v["machine_decidable"]:
        L.append(f"- {m['id']} {m['name']}：{m['desc']}")
    L.append("")
    L.append("必须人工确认（本工具不下结论）：")
    for m in v["human_review"]:
        L.append(f"- {m['item']}")
    return "\n".join(L)


def main(argv=None):
    ap = argparse.ArgumentParser(description="核验 notes.json 的锚点、引文、数字、结构与覆盖")
    ap.add_argument("--work", default="/app/work")
    ap.add_argument("--paper", default="")
    ap.add_argument("--notes", default="")
    ap.add_argument("--min-kp", type=int, default=10)
    ap.add_argument("--min-findings", type=int, default=2)
    ap.add_argument("--json", action="store_true", help="stdout 只输出 JSON 摘要")
    args = ap.parse_args(argv)
    verdict, status = run(args.work, args.paper or None, args.notes or None,
                          args.min_kp, args.min_findings)
    summary = {"status": status, "case_id": verdict.get("case_id"),
               "blocking": verdict.get("blocking_failures"),
               "major": verdict.get("major_failures"),
               "metrics": verdict.get("metrics")}
    if args.json:
        print(json.dumps(summary, ensure_ascii=False))
    else:
        print(render_md(verdict))
    log(f"verification {status}")
    return {"pass": 0, "partial": 1, "fail": 2}[status]


if __name__ == "__main__":
    sys.exit(main())
