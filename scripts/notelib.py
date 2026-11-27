#!/usr/bin/env python3
"""notelib.py — 笔记核验与组装共用的确定性工具。

只做文本规范化、数字抽取、锚点索引，不含业务判断；verify_notes.py 与 assemble_result.py
都从这里取同一套定义，保证"核验口径"与"组装口径"一致。
"""
from __future__ import annotations

import json
import os
import re
import unicodedata

CJK_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf]")
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212\ufe58\ufe63\uff0d"
QUOTES = {"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
          "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
          "\u00ab": '"', "\u00bb": '"', "\u2039": "'", "\u203a": "'"}
LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi",
             "\ufb04": "ffl", "\ufb05": "ft", "\ufb06": "st"}
SOFT_HYPHEN = "\u00ad\u200b\u200c\u200d\ufeff"
NUM_RE = re.compile(r"(?<![\w.])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
                    r"(?:[eE][-+]?\d+)?%?(?![\w])")
# 带量级单位/中文万一位的数：4.5 million / 36M / 450万 / 3.5亿
SCALED_RE = re.compile(
    r"(?<![\w.])([-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)\s*"
    r"(million|billion|thousand|bn|mn|[KMB](?![A-Za-z])|万|亿|千|百)")
# 上标指数：10^{−9} / 10^-9（必须出现 ^，否则 "100,000" 会被误切成 10^0）
EXP_RE = re.compile(r"(?<![\w.])10\s*\^\s*\{?\s*[-−–]?\s*(\d{1,3})\s*\}?")
SCI_RE = re.compile(r"(?<![\w.])([-+]?\d+(?:\.\d+)?)[eE]([-+]?\d{1,3})(?![\w])")
UNIT_SCALE = {"million": 1e6, "billion": 1e9, "thousand": 1e3, "bn": 1e9, "mn": 1e6,
              "K": 1e3, "M": 1e6, "B": 1e9, "万": 1e4, "亿": 1e8, "千": 1e3, "百": 1e2}


def numeric_tokens(s):
    """返回 [(display_token, value_float)]；同时覆盖 4.5 million / 36M / 450万 / 10^{-9}。"""
    s = unicodedata.normalize("NFKC", s or "")
    out, spans = [], []

    def free(a, b):
        return all(b <= x or a >= y for x, y in spans)

    for m in SCALED_RE.finditer(s):
        if not free(m.start(), m.end()):
            continue
        try:
            base = float(m.group(1).replace(",", ""))
        except ValueError:
            continue
        val = base * UNIT_SCALE.get(m.group(2), 1.0)
        out.append((m.group(0).strip(), val))
        spans.append((m.start(), m.end()))
    for m in SCI_RE.finditer(s):
        if not free(m.start(), m.end()):
            continue
        try:
            val = float(m.group(1)) * (10 ** int(m.group(2)))
        except (ValueError, OverflowError):
            continue
        out.append((m.group(0), val))
        spans.append((m.start(), m.end()))
    for m in EXP_RE.finditer(s):
        if not free(m.start(), m.end()):
            continue
        try:
            out.append((m.group(0), 10.0 ** (-int(m.group(1)))))
            spans.append((m.start(), m.end()))
        except (ValueError, OverflowError):
            pass
    for m in NUM_RE.finditer(s):
        if not free(m.start(), m.end()):
            continue
        tok = m.group(0)
        core = tok.replace(",", "").replace("%", "")
        try:
            val = float(core)
        except ValueError:
            continue
        out.append((tok, val))
        spans.append((m.start(), m.end()))
    return out


def numeric_values(s):
    return {round(v, 12) for _, v in numeric_tokens(s)}


def norm_text(s, keep_case=False):
    """规范化：NFKC → 去软连字符 → 统一破折号/引号/连字 → 折叠空白。"""
    if not s:
        return ""
    s = unicodedata.normalize("NFKC", str(s))
    for k, v in LIGATURES.items():
        s = s.replace(k, v)
    for ch in DASHES:
        s = s.replace(ch, "-")
    for k, v in QUOTES.items():
        s = s.replace(k, v)
    for ch in SOFT_HYPHEN:
        s = s.replace(ch, "")
    s = re.sub(r"\s+", " ", s).strip()
    return s if keep_case else s.lower()


def loose_key(s):
    """只保留字母数字：容忍 PDF 丢空格/丢连字符（English-to-German ↔ Englishto-German）。"""
    s = norm_text(s, keep_case=True)
    return re.sub(r"[^0-9a-zA-Z\u4e00-\u9fff]", "", s).lower()


def norm_ws(s):
    """只折叠空白，不做大小写/符号归一（用于展示与摘录）。"""
    return re.sub(r"\s+", " ", (s or "")).strip()


def cjk_ratio(s):
    if not s:
        return 0.0
    cjk = len(CJK_RE.findall(s))
    alnum = len(re.findall(r"[A-Za-z0-9]", s))
    total = cjk + alnum
    return (cjk / total) if total else 0.0


def numbers_in(s):
    """抽取数值 token（含千分位/百分比/科学计数），返回规范化字符串列表。"""
    out = []
    for m in NUM_RE.finditer(s or ""):
        tok = m.group(0)
        tok = tok.replace(",", "").replace("%", "")
        try:
            f = float(tok)
        except ValueError:
            continue
        out.append(fmt_num(f, raw=tok))
    return out


def fmt_num(f, raw=None):
    if raw and ("e" in raw.lower()):
        return raw.lower()
    if abs(f - round(f)) < 1e-9:
        return str(int(round(f)))
    s = f"{f:.6f}".rstrip("0").rstrip(".")
    return s


def norm_num_set(nums):
    s = set()
    for n in nums:
        s.add(n)
        try:
            f = float(n)
            s.add(fmt_num(f))
        except ValueError:
            pass
    return s


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def dump_json(path, obj):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, ensure_ascii=False, indent=1)


def find_paper(work):
    for name in ("paper.json",):
        p = os.path.join(work, name)
        if os.path.isfile(p):
            return load_json(p)
    return None


def anchor_index(paper):
    """pid/aid → {text, page, sid, kind}。quote 校验只认我们真实解析出来的锚点。"""
    idx = {}
    for p in paper.get("paragraphs") or []:
        idx[p["pid"]] = {"anchor": p["pid"], "kind": p.get("kind"), "page": p.get("page"),
                         "sid": p.get("sid"), "text": p.get("text") or "",
                         "page_end": p.get("page_end")}
    for key, kind in (("figures", "figure"), ("tables", "table"), ("equations", "equation")):
        for it in paper.get(key) or []:
            idx[it["aid"]] = {"anchor": it["aid"], "kind": kind, "page": it.get("page"),
                              "sid": it.get("sid"),
                              "text": it.get("caption") or it.get("text") or "",
                              "page_end": it.get("page")}
    refs = paper.get("references") or {}
    if refs.get("sid"):
        idx[refs["sid"]] = {"anchor": refs["sid"], "kind": "references",
                            "page": None, "sid": refs.get("sid"),
                            "text": " ".join(it.get("text", "") for it in refs.get("items") or []),
                            "page_end": None}
    return idx


def match_quote(quote, anchor_texts):
    """返回 exact / loose / fail。"""
    q = norm_text(quote)
    if not q or len(q) < 8:
        return "too_short"
    hay = " ".join(norm_text(t) for t in anchor_texts)
    if not hay:
        return "fail"
    if q in hay:
        return "exact"
    qk, hk = loose_key(quote), loose_key(hay)
    if qk and qk in hk:
        return "loose"
    return "fail"


def section_lookup(paper):
    return {s["sid"]: s for s in paper.get("sections") or []}


def effective_role(paper, sid):
    """子章节 role=other 时继承父章节 role（3.2.1 属于 method）。"""
    by = section_lookup(paper)
    seen = set()
    cur = by.get(sid)
    while cur and cur["sid"] not in seen:
        seen.add(cur["sid"])
        if cur.get("role") and cur["role"] != "other":
            return cur["role"]
        cur = by.get(cur.get("parent")) if cur.get("parent") else None
    return "other"


def paper_order(paper):
    return {s["sid"]: i for i, s in enumerate(paper.get("sections") or [])}


def text_of_anchors(idx, anchors):
    """按原文阅读顺序（pid 数字序 / 图表按出现序）拼接锚定文本，避免调用方给乱序锚点导致误判。"""
    def key(a):
        m = re.match(r"^p(\d+)$", a)
        if m:
            return (0, int(m.group(1)), "")
        m = re.match(r"^([fte])(\d+)$", a)
        if m:
            return (1, int(m.group(2)), m.group(1))
        return (2, 0, a)
    ordered = sorted([a for a in anchors if a in idx], key=key)
    return [idx[a]["text"] for a in ordered]
