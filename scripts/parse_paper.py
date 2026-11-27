#!/usr/bin/env python3
"""parse_paper.py — 把 /input 里的论文材料解析成「可按章节回链」的结构化对象。

职责（全部确定性，不调用模型）：
  1. 发现输入：case.json / task.md / 论文文件（pdf、md、txt、html、docx），不做任何"按标签猜内容"。
  2. PDF：交给 pdf_outline.py（版面内核：字符→行→栏→阅读顺序→结构块），拿到带页码/bbox 的块。
  3. 章节树：优先用块自带 heading_level，再用编号/标题词表校正；过滤被误判成标题的正文行。
  4. 段落单元：稳定 pid（p001…）、所属章节、页码、bbox、字符区间；正文/摘要/图注分类型。
  5. 图表公式与参考文献：图 f1、表 t1、公式 e1、参考文献列表，各自带锚点。
  6. 产出：paper.json（机器用）、digest.md（省 token 的阅读地图）、full.md（全文分段，可读行区间）、
     anchors.csv（人工核对用）。

所有输出都写在 --out 目录；不写 /input，不联网，不编造内容。
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import subprocess
import sys
import time

SCHEMA = "paper-notes/paper/v1"
HERE = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------- 章节角色词表
ROLE_PATTERNS = [
    ("abstract", r"^abstract$|^summary$|^摘要$"),
    ("intro", r"^introduction$|^intro$|^引言$|^前言$|^绪论$"),
    ("related", r"^related\s+work|^background|^literature\s+review|^prior\s+work|^相关工作|^背景"),
    ("method", r"^method|^approach|^model|^architecture|^materials?\s+and\s+methods|"
               r"^experimental\s+(setup|design|procedure|section)|^proposed|^framework|"
               r"^data\s+and\s+method|^residual\s+learning|^deep\s+residual|^network\s+architect|"
               r"^implementation|^formulation|^problem\s+setup|^setup|"
               r"^方法|^模型|^实验设计|^材料与方法"),
    ("result", r"^result|^experiment|^evaluation|^findings|^analysis|^assessment|^benchmark|"
               r"^结果|^实验|^评估|^分析"),
    ("discussion", r"^discussion|^讨论"),
    ("conclusion", r"^conclusion|^concluding|^outlook|^结论|^总结"),
    ("limitation", r"^limitation|^局限"),
    ("references", r"^references?$|^bibliography$|^works\s+cited$|^参考文献$"),
    ("acknowledge", r"^acknowledg|^致谢"),
    ("appendix", r"^appendix|^supplement|^附录|^补充材料"),
]
ROLE_ORDER = ["abstract", "intro", "related", "method", "result", "discussion",
              "conclusion", "limitation", "references", "acknowledge", "appendix"]
CORE_ROLES = {"abstract", "intro", "method", "result", "discussion", "conclusion"}

# 被误判成标题的正文行特征
BAD_HEADING_END = (".", ",", ";", ":", "?", "!", "。", "，", "；", "：")
CAPTION_VERBS = ("summariz", "show", "compare", "report", "present", "give", "list",
                 "provid", "illustrat", "display", "depict", "说明", "给出", "列出")
CAPTION_RE = re.compile(
    r"^(?P<label>Figure|Fig\.?|FIGURE|Table|TABLE|Algorithm|Listing|Scheme|式|图|表)\s*"
    r"(?P<num>[0-9]+[A-Za-z]?|[IVXLC]+)\s*(?P<sep>[:：.\-–—|])?(?P<rest>.*)$", re.S)
SECTION_NUM_RE = re.compile(r"^(\d+(?:\.\d+){0,3})[\s\.]*(.*)$")
CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def log(msg):
    sys.stderr.write(f"[parse] {msg}\n")


def sha256_file(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            b = fh.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def norm_ws(s):
    return re.sub(r"\s+", " ", (s or "")).strip()


# ------------------------------------------------------------------ 输入发现
MATERIAL_EXT = {".pdf", ".md", ".markdown", ".txt", ".html", ".htm", ".docx", ".tex"}
SKIP_NAMES = {"case.json", "task.md", "resources.yaml", "readme.md", "output_contract.json"}


def discover_inputs(indir):
    """返回 case(dict), task_text, materials(list of abs path)。不依赖扩展名白名单猜内容。"""
    case = {}
    task_text = ""
    materials = []
    if not os.path.isdir(indir):
        return case, task_text, materials
    for root, dirs, files in os.walk(indir):
        dirs[:] = [d for d in dirs if not d.startswith((".", "__"))]
        for name in sorted(files):
            p = os.path.join(root, name)
            low = name.lower()
            if low == "case.json":
                try:
                    with open(p, encoding="utf-8") as fh:
                        obj = json.load(fh)
                    if isinstance(obj, dict):
                        # 多个 case.json 时合并（后者补前者缺的键）
                        for k, v in obj.items():
                            case.setdefault(k, v)
                except Exception as exc:
                    log(f"case.json 读取失败: {exc!r}")
                continue
            if low == "task.md" and not task_text:
                try:
                    task_text = open(p, encoding="utf-8", errors="replace").read()
                except Exception:
                    task_text = ""
                continue
            if low in SKIP_NAMES or low.startswith("."):
                continue
            if os.path.splitext(low)[1] in MATERIAL_EXT:
                materials.append(p)
    # 也可能 case.json 里显式给了材料路径
    for key in ("materials", "files", "papers", "pdf", "pdf_path", "source"):
        v = case.get(key)
        cands = v if isinstance(v, list) else ([v] if isinstance(v, str) else [])
        for c in cands:
            if not isinstance(c, str):
                continue
            q = c if os.path.isabs(c) else os.path.join(indir, c)
            if os.path.isfile(q) and q not in materials:
                materials.append(q)
    # 信息量排序：pdf 优先、体积大的优先，保证主文档选对
    materials.sort(key=lambda x: (0 if x.lower().endswith(".pdf") else 1,
                                  -os.path.getsize(x)))
    return case, task_text, materials


# ---------------------------------------------------------------- PDF → 块
def run_layout_kernel(pdf, outdir, max_pages=0, ocr="auto"):
    os.makedirs(outdir, exist_ok=True)
    cmd = [sys.executable, os.path.join(HERE, "pdf_outline.py"),
           "--pdf", pdf, "--out", outdir, "--json"]
    if max_pages:
        cmd += ["--max-pages", str(max_pages)]
    if ocr and ocr != "auto":
        cmd += ["--ocr", ocr]
    t0 = time.time()
    proc = subprocess.run(cmd, capture_output=True, text=True,
                         encoding="utf-8", errors="replace", timeout=300)
    blocks_path = os.path.join(outdir, "blocks.json")
    if not os.path.isfile(blocks_path):
        raise RuntimeError(f"版面内核没有产出 blocks.json (rc={proc.returncode}) "
                           f"{proc.stderr[-400:]}")
    with open(blocks_path, encoding="utf-8") as fh:
        data = json.load(fh)
    data["_kernel"] = {"seconds": round(time.time() - t0, 2), "rc": proc.returncode,
                       "stderr_tail": (proc.stderr or "")[-600:]}
    return data


def blocks_from_text(path):
    """纯文本 / markdown / html / tex：切成块，标题按 markdown 或编号规则识别。"""
    raw = open(path, encoding="utf-8", errors="replace").read()
    ext = os.path.splitext(path)[1].lower()
    if ext in (".html", ".htm"):
        raw = re.sub(r"(?is)<(script|style).*?</\1>", " ", raw)
        raw = re.sub(r"(?i)</(p|div|h[1-6]|li|tr)>", "\n\n", raw)
        raw = re.sub(r"(?s)<[^>]+>", " ", raw)
        raw = re.sub(r"[ \t]+", " ", raw)
    if ext == ".tex":
        raw = re.sub(r"(?m)^\s*%.*$", "", raw)
        raw = re.sub(r"\\(begin|end)\{[^}]*\}", "\n", raw)
        raw = re.sub(r"\\(sub)*section\*?\{([^}]*)\}", r"\n\n## \2\n\n", raw)
        raw = re.sub(r"\\[a-zA-Z]+\*?(\[[^\]]*\])?(\{[^{}]*\})?", " ", raw)
        raw = re.sub(r"[{}$]", "", raw)
    lines = raw.splitlines()
    blocks, order = [], 0
    buf = []

    def flush():
        nonlocal order, buf
        txt = norm_ws(" ".join(buf))
        buf = []
        if not txt:
            return
        blocks.append({"type": "body", "text": txt, "page": 1, "bbox": None,
                       "heading_level": None, "id": f"b{order:04d}", "order": order,
                       "confidence": 0.9, "source": "text-input"})
        order += 1

    for line in lines:
        s = line.rstrip()
        if not s.strip():
            flush()
            continue
        m = re.match(r"^(#{1,6})\s+(.*)$", s.strip())
        if m:
            flush()
            lvl = len(m.group(1))
            blocks.append({"type": "heading", "text": norm_ws(m.group(2)), "page": 1,
                           "bbox": None, "heading_level": lvl, "id": f"b{order:04d}",
                           "order": order, "confidence": 0.85, "source": "text-input"})
            order += 1
            continue
        buf.append(s)
    flush()
    return {"schema": "paper-notes/kernel/v1", "blocks": blocks, "figures": [],
            "tables": [], "formulas": [], "uncertainties": [],
            "source": {"path": path, "pages": 1, "backend": "text", "meta": {}},
            "layout": {"columns": 1}, "status": "ok",
            "_kernel": {"seconds": 0.0, "rc": 0, "stderr_tail": ""}}


# --------------------------------------------------------------- 章节/标题
def clean_heading(text):
    t = norm_ws(text)
    t = re.sub(r"^(\d+(?:\.\d+){0,3})(?=[A-Z\u4e00-\u9fff(])", r"\1 ", t)
    return t


def heading_number(text):
    m = SECTION_NUM_RE.match(text)
    if m and m.group(1):
        return m.group(1), m.group(2).strip()
    return None, text


def looks_like_heading(text, size, body_size):
    t = norm_ws(text)
    if not t or len(t) > 90:
        return False
    if t.endswith(BAD_HEADING_END):
        return False
    words = t.split()
    if len(words) > 14:
        return False
    if t[:1].islower() and not re.match(r"^[a-z]+\s*$", t):
        return False
    num, rest = heading_number(t)
    if num and rest:
        return True
    low = t.lower().strip(" .:0123456789")
    for _, pat in ROLE_PATTERNS:
        if re.search(pat, low, re.I):
            return True
    if size and body_size and size >= body_size * 1.15 and len(t) <= 70:
        return True
    if t.isupper() and 2 <= len(words) <= 8:
        return True
    return False


def role_of(title):
    low = norm_ws(title).lower()
    low = re.sub(r"^\d+(\.\d+)*\s*", "", low).strip(" .:：")
    for role, pat in ROLE_PATTERNS:
        if re.search(pat, low, re.I):
            return role
    return "other"


def build_sections(blocks, body_size):
    """返回 (sections, block_section_index)。sections 按原文顺序。"""
    title_idx = None
    for i, b in enumerate(blocks):
        if b.get("type") == "title":
            title_idx = i
            break
    headings = []
    for i, b in enumerate(blocks):
        if i == title_idx:
            continue
        if b.get("type") not in ("heading", "title"):
            continue
        txt = clean_heading(b.get("text") or "")
        if not looks_like_heading(txt, b.get("size"), body_size):
            continue
        num, rest = heading_number(txt)
        if num:
            lvl = num.count(".") + 1
        else:
            lvl = b.get("heading_level") or 1
        headings.append({"index": i, "order": b.get("order", i), "title": txt,
                         "num": num, "level": max(1, min(lvl, 4)),
                         "page": b.get("page") or 1, "role": role_of(txt)})
    if not headings:
        # 退化：整篇当一个章节，仍能产出可用笔记
        return [{"sid": "S1", "level": 1, "title": "Full text", "role": "other",
                 "num": None, "page_start": blocks[0].get("page", 1) if blocks else 1,
                 "page_end": blocks[-1].get("page", 1) if blocks else 1,
                 "parent": None, "block_range": [0, len(blocks) - 1]}], {}

    sections = []
    stack = []  # (level, sid)
    for hi, h in enumerate(headings):
        sid = f"S{hi + 1}"
        while stack and stack[-1][0] >= h["level"]:
            stack.pop()
        parent = stack[-1][1] if stack else None
        start = h["index"]
        end = (headings[hi + 1]["index"] - 1) if hi + 1 < len(headings) else len(blocks) - 1
        sections.append({"sid": sid, "level": h["level"], "title": h["title"],
                         "role": h["role"], "num": h["num"], "page_start": h["page"],
                         "page_end": blocks[end].get("page", h["page"]) if end >= start else h["page"],
                         "parent": parent, "block_range": [start, end]})
        stack.append((h["level"], sid))
    block_section = {}
    for s in sections:
        for i in range(s["block_range"][0], s["block_range"][1] + 1):
            block_section[i] = s["sid"]
    return sections, block_section


# ---------------------------------------------------------------- 段落单元
def para_kind(b):
    t = b.get("type")
    if t == "title":
        return "title"
    if t == "heading":
        return "heading"
    if t in ("caption",):
        return "caption"
    if t in ("footnote", "footer", "header"):
        return "footnote"
    if t == "formula":
        return "formula"
    return "body"


def build_paragraphs(blocks, block_section, sections_by_id, doc_title):
    paras = []
    pid_n = 0
    used_chars = 0
    for i, b in enumerate(blocks):
        kind = para_kind(b)
        if kind in ("title", "heading"):
            continue
        text = (b.get("rich_text") or b.get("text") or "").strip()
        if not text:
            continue
        # 被误分类为 caption 的正文句：改回 body
        if kind == "caption" and not is_caption_text(text):
            kind = "body"
        sid = block_section.get(i)
        pid_n += 1
        pid = f"p{pid_n:03d}"
        c0 = used_chars + 1
        used_chars += len(text) + 1
        paras.append({
            "pid": pid, "sid": sid, "kind": kind, "page": b.get("page") or 1,
            "page_end": b.get("page") or 1, "bbox": b.get("bbox"),
            "column": b.get("column"), "char_start": c0,
            "char_end": c0 + len(text) - 1, "char_len": len(text),
            "text": text, "heading_level": b.get("heading_level"),
            "size": b.get("size"),
        })
    # 合并跨页续段：上一段以无句末标点结尾且下一段以小写开头 / 同章节
    paras = merge_continuations(paras)
    for n, p in enumerate(paras, 1):
        p["pid"] = f"p{n:03d}"
    return paras


def merge_continuations(paras):
    out = []
    for p in paras:
        if out:
            prev = out[-1]
            same_sid = prev["sid"] == p["sid"]
            prev_tail = prev["text"][-1:] if prev["text"] else ""
            cont = (same_sid and prev["kind"] == p["kind"] == "body"
                    and prev_tail not in ".!?。！？:：" and len(prev["text"]) > 40
                    and (p["text"][:1].islower() or p["char_len"] < 90)
                    and prev["char_len"] + p["char_len"] < 4000)
            if cont:
                prev["text"] = prev["text"] + " " + p["text"]
                prev["char_len"] = len(prev["text"])
                prev["char_end"] = prev["char_start"] + prev["char_len"] - 1
                prev["page_end"] = max(prev["page_end"], p["page"])
                prev["merged"] = prev.get("merged", 0) + 1
                prev["cross_page"] = prev["page"] != p["page"]
                continue
        out.append(p)
    return out


def is_caption_text(text):
    t = norm_ws(text)
    m = CAPTION_RE.match(t)
    if not m:
        return False
    rest = (m.group("rest") or "").strip()
    if not rest:
        return False
    low = rest.lower()
    if m.group("sep") in (":", "：", "—", "–", "|"):
        return True
    if any(low.startswith(v) for v in CAPTION_VERBS) and not m.group("sep"):
        return False
    return len(rest) > 3


# ------------------------------------------------------------ 图表/公式/引用
def capsule(paras):
    """建立 pid → 文本 的快速访问。"""
    return {p["pid"]: p for p in paras}


def extract_items(kernel, paras):
    pmap = capsule(paras)
    by_text = {}
    for p in paras:
        by_text.setdefault(norm_ws(p["text"]), p["pid"])

    def nearest_pid(page, want_kind=None):
        cands = [p for p in paras if want_kind is None or p["kind"] == want_kind]
        cands = [p for p in paras] if not cands else cands
        same = [p for p in cands if p["page"] == page]
        pool = same or cands
        if not pool:
            return None
        return pool[0]["pid"]

    figures, tables, equations = [], [], []
    seen_caption_text = set()
    for p in paras:
        if p["kind"] != "caption":
            continue
        t = norm_ws(p["text"])
        if t in seen_caption_text:
            continue
        m = CAPTION_RE.match(t)
        if not m:
            continue
        label = m.group("label").lower().rstrip(".")
        num = m.group("num")
        if label in ("figure", "fig", "图"):
            aid = f"f{len(figures) + 1}"
            figures.append({"aid": aid, "label": f"Figure {num}", "num": num,
                            "caption": t, "page": p["page"], "bbox": p["bbox"],
                            "para_id": p["pid"]})
        elif label in ("table", "表"):
            aid = f"t{len(tables) + 1}"
            tables.append({"aid": aid, "label": f"Table {num}", "num": num,
                           "caption": t, "page": p["page"], "bbox": p["bbox"],
                           "para_id": p["pid"]})
        elif label in ("algorithm", "listing", "scheme"):
            aid = f"t{len(tables) + 1}"
            tables.append({"aid": aid, "label": f"{label.title()} {num}", "num": num,
                           "caption": t, "page": p["page"], "bbox": p["bbox"],
                           "para_id": p["pid"]})
        seen_caption_text.add(t)

    # 版面内核识别到的图（没有图注正文时也有锚点）
    for fg in kernel.get("figures") or []:
        cap = norm_ws(fg.get("caption") or fg.get("text") or "")
        if cap and any(norm_ws(f["caption"]) == cap for f in figures):
            continue
        if not cap:
            continue
        figures.append({"aid": f"f{len(figures) + 1}", "label": fg.get("label") or "Figure",
                        "num": str(fg.get("num") or ""), "caption": cap,
                        "page": fg.get("page") or 1, "bbox": fg.get("bbox"),
                        "para_id": nearest_pid(fg.get("page") or 1)})

    for b in kernel.get("formulas") or []:
        txt = norm_ws(b.get("text") or "")
        num = b.get("number") or b.get("num") or ""
        if not num:
            mm = re.search(r"\((\d+[a-z]?)\)\s*$", txt)
            num = mm.group(1) if mm else ""
        n = len(equations) + 1
        equations.append({"aid": f"e{n}",
                          "label": f"Eq. ({num})" if num else f"Eq. #{n}",
                          "num": str(num), "numbered": bool(num), "text": txt[:500],
                          "page": b.get("page") or 1, "bbox": b.get("bbox"),
                          "para_id": nearest_pid(b.get("page") or 1, "formula")})
    if equations and not any(e["numbered"] for e in equations):
        figures_note = True  # 编号可从图注/正文交叉引用补，但不猜：交由笔记用页码锚定

    # 参考文献：references 章节内按 [n] / n. 切分
    return figures, tables, equations


def extract_references(paras, sections):
    ref_sec = None
    for s in sections:
        if s["role"] == "references":
            ref_sec = s
            break
    if not ref_sec:
        return {"aid": "refs", "count": 0, "items": [], "sid": None, "note": "未识别到参考文献章节"}
    body = [p for p in paras if p["sid"] == ref_sec["sid"] and p["kind"] in ("body", "footnote")]
    text = "\n".join(p["text"] for p in body)
    items, cur = [], []
    for line in text.split("\n"):
        m = re.match(r"^\s*(\[\d+\]|\d+\.)\s*", line)
        if m:
            if cur:
                items.append(norm_ws(" ".join(cur)))
            cur = [line[m.end():]]
        elif cur:
            cur.append(line)
    if cur:
        items.append(norm_ws(" ".join(cur)))
    items = [it for it in items if len(it) > 15]
    return {"aid": ref_sec["sid"], "sid": ref_sec["sid"], "count": len(items),
            "items": [{"idx": i + 1, "text": t[:400]} for i, t in enumerate(items)],
            "note": "" if items else "章节存在但未能切分条目"}


# ------------------------------------------------------------------- 元数据
def detect_meta(blocks, paras, sections, filename):
    meta = {"title": None, "authors": [], "year": None, "venue": None,
            "title_source": None, "confidence": {}}
    # 标题：type=title 块；否则第一页字号最大的短块
    title_blk = next((b for b in blocks if b.get("type") == "title"), None)
    if title_blk:
        meta["title"] = norm_ws(title_blk.get("text"))
        meta["title_source"] = "layout:title-block"
        meta["confidence"]["title"] = 0.95
    else:
        cands = [b for b in blocks[:40] if b.get("size") and b.get("type") == "body"]
        if cands:
            best = max(cands, key=lambda b: (b.get("size") or 0) * (1 if len(norm_ws(b.get("text"))) < 160 else 0))
            meta["title"] = norm_ws(best.get("text"))[:300]
            meta["title_source"] = "layout:max-font"
            meta["confidence"]["title"] = 0.6
    if not meta["title"]:
        meta["title"] = os.path.splitext(os.path.basename(filename))[0]
        meta["title_source"] = "filename"
        meta["confidence"]["title"] = 0.3
    # 作者：标题块之后的 1-3 个短块，含逗号/and/@
    if title_blk:
        idx = blocks.index(title_blk)
        for b in blocks[idx + 1: idx + 4]:
            t = norm_ws(b.get("text") or "")
            if not t or b.get("type") in ("heading", "title"):
                break
            if len(t) < 300 and re.search(r"[,;]| and |@|University|Institute|Department|大学|学院", t):
                meta["authors"].append(t)
            else:
                break
    if meta["authors"]:
        meta["confidence"]["authors"] = 0.55
    # 年份/期刊：前两页找 19xx/20xx
    head = " ".join(norm_ws(p["text"]) for p in paras if p["page"] <= 2)[:4000]
    ym = re.findall(r"\b(19[89]\d|20[0-4]\d)\b", head)
    if ym:
        meta["year"] = max(ym)
        meta["confidence"]["year"] = 0.5
    # 出版方/期刊不做猜测：只在明确写出 "arXiv:xxxx" 时记录编号，其余留空（不编造）
    am = re.search(r"arXiv:\s*(\d{4}\.\d{4,5})", head, re.I)
    if am:
        meta["arxiv"] = am.group(1)
        meta["confidence"]["arxiv"] = 0.7
    return meta


def abstract_para(paras, sections):
    for s in sections:
        if s["role"] == "abstract":
            for p in paras:
                if p["sid"] == s["sid"] and p["kind"] != "heading":
                    return p
    # 没有 Abstract 标题时：第一页第一段
    for p in paras:
        if p["page"] == 1 and p["char_len"] > 200:
            return p
    return None


# ------------------------------------------------------------------- 输出
def build_digest(paper, budget_chars=42000):
    """省 token 的阅读地图：结构 + 摘要 + 图表 + 每节首段要点；超预算再压缩。"""
    lines = []
    src = paper["source"]
    lines.append(f"# {paper['meta']['title']}")
    lines.append("")
    lines.append(f"case_id: `{paper['case'].get('case_id', '')}` | "
                 f"source: {src['kind']} / {src['pages']} pages / backend={src['backend']} | "
                 f"paras={paper['stats']['n_paragraphs']} sections={paper['stats']['n_sections']}")
    if paper.get("task"):
        lines.append("")
        lines.append("**TASK**（来自 case.json / task.md，按其字段作答）:")
        lines.append("```")
        lines.append(paper["task"].strip()[:2500])
        lines.append("```")
    lines.append("")
    lines.append("## 章节地图（笔记骨架必须按此顺序，sid 用作出处）")
    for s in paper["sections"]:
        indent = "  " * (s["level"] - 1)
        eff = s.get("role_effective") or s["role"]
        tag = eff if eff == s["role"] else f"{eff}←{s['role']}"
        lines.append(f"- {indent}{s['sid']} `{s['title']}` [{tag}] "
                     f"p.{s['page_start']}-{s['page_end']} · {len(s['para_ids'])} 段 · {s['char_count']} 字符")
    lines.append("")
    ab = paper.get("abstract")
    if ab:
        lines.append(f"## 摘要（{ab['pid']}, p.{ab['page']}）")
        lines.append(ab["text"])
        lines.append("")
    if paper["figures"] or paper["tables"]:
        lines.append("## 图表清单")
        for f in paper["figures"]:
            lines.append(f"- {f['aid']} {f['label']} p.{f['page']} (锚 {f['para_id']}): {f['caption'][:220]}")
        for t in paper["tables"]:
            lines.append(f"- {t['aid']} {t['label']} p.{t['page']} (锚 {t['para_id']}): {t['caption'][:220]}")
        lines.append("")
    if paper["equations"]:
        lines.append("## 公式清单")
        for e in paper["equations"][:40]:
            lines.append(f"- {e['aid']} {e['label']} p.{e['page']}: {e['text'][:160]}")
        lines.append("")
    if paper["references"]["count"]:
        lines.append(f"## 参考文献：{paper['references']['count']} 条（前 15）")
        for it in paper["references"]["items"][:15]:
            lines.append(f"- [{it['idx']}] {it['text'][:200]}")
        lines.append("")
    head = "\n".join(lines)
    # 每节首段/末段摘要，帮助定位，不塞全文
    detail = ["## 各节首末段（定位用；正文用 full.md 读行区间）"]
    for s in paper["sections"]:
        plist = [p for p in paper["paragraphs"] if p["sid"] == s["sid"] and p["kind"] == "body"]
        if not plist:
            continue
        detail.append("")
        detail.append(f"### {s['sid']} {s['title']} [{s['role']}] p.{s['page_start']}-{s['page_end']}")
        first = plist[0]
        detail.append(f"- 首段 {first['pid']} (p.{first['page']}, {first['char_len']} 字符): "
                      f"{first['text'][:420]}")
        if len(plist) > 1:
            last = plist[-1]
            detail.append(f"- 末段 {last['pid']} (p.{last['page']}, {last['char_len']} 字符): "
                          f"{last['text'][:300]}")
        nums = [p["pid"] for p in plist]
        detail.append(f"- 本节全部段落 id: {', '.join(nums)}")
    out = head + "\n" + "\n".join(detail)
    if len(out) > budget_chars:
        out = out[:budget_chars] + "\n\n[digest 已按字符预算截断；完整正文见 full.md]"
    return out, len(out)


def build_full(paper):
    lines = [f"# FULL TEXT — {paper['meta']['title']}", ""]
    cur = None
    for p in paper["paragraphs"]:
        if p["sid"] != cur:
            cur = p["sid"]
            sec = paper["sections_by_id"].get(cur) if isinstance(paper.get("sections_by_id"), dict) else None
            title = next((s["title"] for s in paper["sections"] if s["sid"] == cur), "")
            role = next((s["role"] for s in paper["sections"] if s["sid"] == cur), "")
            lines.append("")
            lines.append(f"## {cur} {title} [{role}]")
            lines.append("")
        tag = p["kind"]
        pg = p["page"] if p["page"] == p["page_end"] else f"{p['page']}-{p['page_end']}"
        lines.append(f"<!-- {p['pid']} p.{pg} {tag} -->")
        lines.append(p["text"])
        lines.append("")
    return "\n".join(lines)


def build_anchors_csv(paper, path):
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["anchor", "type", "sid", "page", "chars", "head"])
        for p in paper["paragraphs"]:
            w.writerow([p["pid"], p["kind"], p["sid"] or "", p["page"], p["char_len"],
                        norm_ws(p["text"])[:80]])
        for k in ("figures", "tables", "equations"):
            for it in paper[k]:
                w.writerow([it["aid"], k[:-1], it.get("sid") or "", it["page"], "",
                            norm_ws(it.get("caption") or it.get("text") or "")[:80]])


def main(argv=None):
    ap = argparse.ArgumentParser(description="论文 → 章节化段落单元 + 锚点")
    ap.add_argument("--input", default="/input", help="输入目录（默认 /input）")
    ap.add_argument("--out", default="/app/work", help="工作目录（默认 /app/work）")
    ap.add_argument("--max-pages", type=int, default=0, help="只读前 N 页（0=全部）")
    ap.add_argument("--ocr", default="auto", choices=["auto", "on", "off"])
    ap.add_argument("--digest-budget", type=int, default=42000, help="digest.md 字符预算")
    ap.add_argument("--text", default="", help="直接指定单个论文文件（跳过发现）")
    args = ap.parse_args(argv)

    t0 = time.time()
    os.makedirs(args.out, exist_ok=True)
    case, task_text, materials = discover_inputs(args.input)
    if args.text:
        materials = [args.text]
    uncertainties = []
    if not materials:
        out = {"schema": SCHEMA, "status": "failed", "case": case, "task": task_text,
               "uncertainties": [{"kind": "no_material",
                                  "reason": f"在 {args.input} 下没有发现可解析的论文文件"}],
               "source": {}, "meta": {}, "sections": [], "paragraphs": [],
               "figures": [], "tables": [], "equations": [],
               "references": {"count": 0, "items": []},
               "stats": {}, "timing": {"seconds": round(time.time() - t0, 2)}}
        json.dump(out, open(os.path.join(args.out, "paper.json"), "w", encoding="utf-8"),
                  ensure_ascii=False, indent=1)
        log("no material found; wrote failed paper.json")
        return 2

    primary = materials[0]
    kind = "pdf" if primary.lower().endswith(".pdf") else "text"
    kernel_error = None
    if kind == "pdf":
        try:
            kernel = run_layout_kernel(primary, os.path.join(args.out, "kernel"), args.max_pages, args.ocr)
        except Exception as exc:  # 加密 / 损坏 / 后端缺失：如实报告，不中断
            kernel_error = str(exc)[:400]
            kernel = {"blocks": [], "figures": [], "tables": [], "formulas": [],
                      "uncertainties": [], "status": "failed",
                      "source": {"path": primary, "pages": 0, "backend": "none"}, "layout": {}}
    else:
        kernel = blocks_from_text(primary)
    if kernel.get("status") == "failed":
        uncertainties.append({"kind": "kernel_failed", "reason": "版面内核未能读取任何文字"})
    if kernel_error:
        enc = bool(re.search(r"encrypt|password|needs_pass|authenticate|密码", kernel_error, re.I))
        uncertainties.append({
            "kind": "encrypted_pdf" if enc else "kernel_exception",
            "reason": ("PDF 需要密码/被加密，无法读取正文" if enc else "版面内核异常") + f": {kernel_error}",
            "action": ("请提供无密码版本，或在允许时用密码打开后另存；在此之前不应编造正文" if enc
                       else "检查文件是否为有效 PDF；可尝试 --ocr 或换后端")})
    blocks = kernel.get("blocks") or []
    layout = kernel.get("layout") or {}
    body_size = layout.get("body_font_size") or 10.0

    sections, block_section = build_sections(blocks, body_size)
    paras = build_paragraphs(blocks, block_section, {}, None)
    meta = detect_meta(blocks, paras, sections, primary)
    figures, tables, equations = extract_items(kernel, paras)
    if equations and not any(e["numbered"] for e in equations):
        uncertainties.append({"kind": "equation_numbers_not_detected",
                              "reason": "公式编号未从版面识别；笔记请用 e<序号> + 页码锚定，不要猜编号"})
    references = extract_references(paras, sections)
    # 回填每节 para_ids、字符数；子章节 role=other 时继承父章节 role
    by_id = {s["sid"]: s for s in sections}
    for s in sections:
        s["para_ids"] = [p["pid"] for p in paras if p["sid"] == s["sid"]]
        s["char_count"] = sum(p["char_len"] for p in paras if p["sid"] == s["sid"])
    for s in sections:
        cur, seen = s, set()
        s["role_effective"] = s["role"]
        while cur and cur["sid"] not in seen:
            seen.add(cur["sid"])
            if cur.get("role") and cur["role"] != "other":
                s["role_effective"] = cur["role"]
                break
            cur = by_id.get(cur.get("parent")) if cur.get("parent") else None
    # 图注段与图表块的 sid
    pmap = {p["pid"]: p for p in paras}
    for group in (figures, tables, equations):
        for it in group:
            pid = it.get("para_id")
            it["sid"] = pmap.get(pid, {}).get("sid") if pid else None

    ab = abstract_para(paras, sections)
    roles_present = [s.get("role_effective") or s["role"] for s in sections]
    missing_core = [r for r in ("intro", "method", "result", "conclusion") if r not in roles_present]
    if missing_core:
        uncertainties.append({"kind": "missing_core_sections", "roles": missing_core,
                              "reason": "标题识别未找到这些核心章节，笔记中需按实际章节如实说明"})
    if layout.get("columns", 1) > 1:
        uncertainties.append({"kind": "multi_column", "columns": layout["columns"],
                              "reason": "多栏版面，阅读顺序由版面内核按栏带排序；跨栏断段已在段落合并中处理"})
    for u in kernel.get("uncertainties") or []:
        uncertainties.append(dict(u, kind="kernel:" + str(u.get("kind"))))
    if kernel.get("source", {}).get("backend") in ("pypdf", "pdfplumber"):
        uncertainties.append({"kind": "degraded_backend",
                              "reason": f"PDF 后端降级为 {kernel['source']['backend']}，几何/字号可能不准"})
    if not references["count"]:
        uncertainties.append({"kind": "references_not_parsed",
                              "reason": "未切分出参考文献条目（可能无参考文献章节或为图片）"})
    if len(materials) > 1:
        uncertainties.append({"kind": "multiple_materials", "count": len(materials),
                              "files": [os.path.basename(m) for m in materials[1:6]],
                              "reason": "一题多材料；主文档已解析，其余未纳入笔记"})

    u_kinds = {str(u.get("kind")) for u in uncertainties}
    next_actions = []
    if any("no_text_layer" in k or "ocr_unavailable" in k for k in u_kinds):
        next_actions.append("本机无可用的文字层/OCR 后端：安装 OCR（tesseract 或 pymupdf-ocr）后重跑 --ocr on，"
                            "或请用户提供带文字层的 PDF/文本；在此之前不要写笔记内容")
    if any("encrypted" in k for k in u_kinds):
        next_actions.append("PDF 被加密：请提供无密码文件；不要猜测正文")
    if missing_core:
        next_actions.append(f"未识别到核心章节 {missing_core}：按实际解析出的章节写笔记，并在 uncertainty 中说明")
    status = "ok" if paras else "failed"
    status_reason = "" if paras else (
        "未能从材料中提取任何文字（可能是扫描件无文字层、加密 PDF、或文件损坏）；"
        "已如实记录原因，未生成任何笔记内容")
    paper = {
        "schema": SCHEMA,
        "case": {k: v for k, v in case.items() if k not in ("materials",)},
        "task": task_text or (case.get("task") or ""),
        "source": {
            "path": os.path.abspath(primary), "sha256": sha256_file(primary),
            "kind": kind, "pages": kernel.get("source", {}).get("pages", 0),
            "backend": kernel.get("source", {}).get("backend", "text"),
            "layout": layout, "materials": [os.path.abspath(m) for m in materials],
            "kernel_seconds": kernel.get("_kernel", {}).get("seconds"),
        },
        "meta": meta,
        "sections": sections,
        "paragraphs": paras,
        "figures": figures, "tables": tables, "equations": equations,
        "references": references,
        "abstract": ({"pid": ab["pid"], "page": ab["page"], "text": ab["text"]} if ab else None),
        "stats": {
            "n_sections": len(sections), "n_paragraphs": len(paras),
            "n_body": sum(1 for p in paras if p["kind"] == "body"),
            "n_captions": sum(1 for p in paras if p["kind"] == "caption"),
            "chars": sum(p["char_len"] for p in paras),
            "est_tokens": int(sum(p["char_len"] for p in paras) / 2.2),
            "n_figures": len(figures), "n_tables": len(tables), "n_equations": len(equations),
            "n_references": references["count"],
            "roles_present": sorted(set(roles_present)),
            "core_roles_missing": missing_core,
        },
        "uncertainties": uncertainties,
        "status": status,
        "status_reason": status_reason,
        "next_actions": next_actions,
        "timing": {"seconds": round(time.time() - t0, 2)},
    }
    # sections_by_id 便于脚本内部使用（不写进 JSON，避免膨胀）
    digest, dlen = build_digest({**paper, "sections_by_id": {s["sid"]: s for s in sections}},
                                args.digest_budget)
    full = build_full(paper)
    with open(os.path.join(args.out, "paper.json"), "w", encoding="utf-8") as fh:
        json.dump(paper, fh, ensure_ascii=False, indent=1)
    with open(os.path.join(args.out, "digest.md"), "w", encoding="utf-8") as fh:
        fh.write(digest)
    with open(os.path.join(args.out, "full.md"), "w", encoding="utf-8") as fh:
        fh.write(full)
    build_anchors_csv(paper, os.path.join(args.out, "anchors.csv"))
    summary = {
        "status": paper["status"], "case_id": case.get("case_id"),
        "title": meta["title"], "pages": paper["source"]["pages"],
        "backend": paper["source"]["backend"], "sections": len(sections),
        "paragraphs": len(paras), "figures": len(figures), "tables": len(tables),
        "equations": len(equations), "references": references["count"],
        "digest_chars": dlen, "full_chars": len(full),
        "core_roles_missing": missing_core, "uncertainties": len(uncertainties),
        "seconds": round(time.time() - t0, 2),
    }
    with open(os.path.join(args.out, "parse_summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, ensure_ascii=False, indent=1)
    print(json.dumps(summary, ensure_ascii=False))
    log(f"done {summary['sections']} sections, {len(paras)} paragraphs, {summary['seconds']}s")
    return 0 if paper["status"] == "ok" else 2


if __name__ == "__main__":
    sys.exit(main())
