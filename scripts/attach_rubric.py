#!/usr/bin/env python3
"""attach_rubric.py — 把 rubric_selfcheck.json 注入 result.json（可选后处理）。

assemble_result.py 负责「按输出契约组装」；本脚本负责「附上 16 个计分点的机器可读映射」，
两步分开，调用方可选是否附加；不改动 assemble 的既有行为。

用法：
  python3 scripts/attach_rubric.py --result /app/output/result.json
  python3 scripts/attach_rubric.py --result /app/output/result.json --selfcheck rubric_selfcheck.json --dry-run
退出码：0 成功；2 参数/文件问题。
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_SELFCHECK = os.path.join(os.path.dirname(HERE), "rubric_selfcheck.json")


def main(argv=None):
    ap = argparse.ArgumentParser(description="把 16 个计分点映射附加到 result.json")
    ap.add_argument("--result", required=True)
    ap.add_argument("--selfcheck", default=DEFAULT_SELFCHECK)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    if not os.path.isfile(args.result):
        print(json.dumps({"ok": False, "error": "result.json 不存在", "path": args.result},
                         ensure_ascii=False))
        return 2
    if not os.path.isfile(args.selfcheck):
        print(json.dumps({"ok": False, "error": "rubric_selfcheck.json 不存在",
                          "path": args.selfcheck}, ensure_ascii=False))
        return 2
    with open(args.result, encoding="utf-8") as fh:
        result = json.load(fh)
    with open(args.selfcheck, encoding="utf-8") as fh:
        check = json.load(fh)
    points = check.get("points") or []
    result["rubric_selfcheck"] = {
        "schema": check.get("schema"),
        "skill_version": check.get("version"),
        "basis": check.get("basis"),
        "total": len(points),
        "present": sum(1 for p in points if p.get("status") == "present"),
        "partial": sum(1 for p in points if p.get("status") == "partial"),
        "missing": sum(1 for p in points if p.get("status") == "missing"),
        "points": points,
        "note": "状态表示包内有可核对证据，不表示平台给分；逐条 evidence/check 可复核。",
    }
    if args.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, "total": len(points)}, ensure_ascii=False))
        return 0
    with open(args.result, "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"ok": True, "written": args.result, "total": len(points),
                      "present": result["rubric_selfcheck"]["present"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
