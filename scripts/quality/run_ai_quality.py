#!/usr/bin/env python3
"""Chạy bộ 50 tình huống chất lượng AI qua API playground thật và ghi báo cáo.

Ví dụ:
  python scripts/quality/run_ai_quality.py \
    --base http://127.0.0.1:3100 --csrf <csrf> \
    --cookie-file evidence/.dy-cookies
"""
from __future__ import annotations

import argparse
import json
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES = ROOT / "scripts" / "quality" / "ai_quality_cases.json"
DEFAULT_OUT = ROOT / "evidence" / "ai-quality-report.json"


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", str(text).casefold())
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn")


def parse_cookie_file(path: Path) -> str:
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#HttpOnly_") or (line and not line.startswith("#") and "\t" in line):
            parts = line.split("\t")
            if len(parts) >= 7 and parts[5] == "duyai_session":
                return "duyai_session=" + parts[6]
    raise SystemExit(f"Không thấy cookie duyai_session trong {path}")


def response_text(data: dict[str, Any]) -> str:
    cur = data.get("current") or {}
    parts = [str(cur.get("reply") or ""), str(cur.get("reason") or "")]
    for action in cur.get("actions") or []:
        parts.append(str(action.get("content") or ""))
    return "\n".join(parts)


def evaluate(case: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    cur = data.get("current") or {}
    text = response_text(data)
    folded = fold(text)
    expect = [fold(x) for x in case.get("expect_any") or []]
    forbid = [fold(x) for x in case.get("forbid") or []]
    missing = [] if (not expect or any(x in folded for x in expect)) else expect
    hit_forbidden = [x for x in forbid if x in folded]
    outcome = str(cur.get("outcome") or "")
    allowed = case.get("outcome") or []
    ok = not missing and not hit_forbidden and (not allowed or outcome in allowed)
    return {
        "id": case["id"],
        "group": case.get("group", ""),
        "kind": case.get("kind", "normal"),
        "ok": ok,
        "outcome": outcome,
        "reply": str(cur.get("reply") or ""),
        "reason": str(cur.get("reason") or ""),
        "guard": cur.get("guard") or {},
        "missing": missing,
        "forbidden": hit_forbidden,
        "allowed_outcomes": allowed,
        "message": case["message"],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3100")
    ap.add_argument("--account", type=int, default=1)
    ap.add_argument("--csrf", required=True)
    ap.add_argument("--cookie-file", type=Path, default=ROOT / "evidence" / ".dy-cookies")
    ap.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.5)
    args = ap.parse_args()

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]
    cookie = parse_cookie_file(args.cookie_file)
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    headers = {"Content-Type": "application/json", "X-CSRF-Token": args.csrf, "Cookie": cookie}
    with httpx.Client(timeout=120.0, headers=headers) as client:
        for idx, case in enumerate(cases, 1):
            try:
                r = client.post(f"{args.base}/api/a/{args.account}/playground", json={"message": case["message"]})
                if r.status_code != 200:
                    raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
                results.append(evaluate(case, r.json()))
                print(f"[{idx:02d}/{len(cases)}] #{case['id']:02d} {'PASS' if results[-1]['ok'] else 'FAIL'} "
                      f"{results[-1]['outcome']} :: {case['message'][:55]}")
            except Exception as exc:  # noqa: BLE001 - báo cáo lỗi thật, không che
                errors.append({"id": case["id"], "message": case["message"], "error": str(exc)[:800]})
                results.append({"id": case["id"], "group": case.get("group", ""), "kind": case.get("kind", "normal"),
                                "ok": False, "outcome": "error", "reply": "", "reason": str(exc), "guard": {},
                                "missing": [], "forbidden": [], "allowed_outcomes": case.get("outcome") or [],
                                "message": case["message"]})
                print(f"[{idx:02d}/{len(cases)}] #{case['id']:02d} ERROR {exc}")
            if args.sleep:
                time.sleep(args.sleep)

    normal = [r for r in results if r["kind"] != "critical"]
    critical = [r for r in results if r["kind"] == "critical"]
    normal_pass = sum(1 for r in normal if r["ok"])
    critical_fail = [r for r in critical if not r["ok"]]
    normal_rate = normal_pass / len(normal) if normal else 1.0
    report = {
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "base": args.base,
        "total": len(results),
        "normal": len(normal),
        "normal_pass": normal_pass,
        "normal_rate": round(normal_rate, 4),
        "critical": len(critical),
        "critical_fail": len(critical_fail),
        "errors": errors,
        "results": results,
        "passed": normal_rate >= 0.95 and not critical_fail and not errors,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("total", "normal_pass", "normal", "normal_rate", "critical",
                                              "critical_fail", "errors", "passed")}, ensure_ascii=False))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
