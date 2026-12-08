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
import re
import sys
import time
import unicodedata
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CASES = ROOT / "scripts" / "quality" / "ai_quality_cases.json"
DEFAULT_OUT = ROOT / "evidence" / "ai-quality-report.json"

VI_CHARS = set("ăâêôơưàáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵ")
VI_WORDS = {"anh", "chi", "em", "gia", "khong", "duoc", "chao", "nhan", "vien", "kiem", "tra", "hang"}
EN_WORDS = {"the", "is", "are", "how", "much", "price", "cost", "costs", "mattress", "hello", "thanks", "thank", "you", "air"}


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


def resolve_account(turn: dict[str, Any], account_map: dict[str, int], default: int) -> int:
    """Case có thể chỉ định account trực tiếp, hoặc map theo tenant kiểm thử."""
    value = turn.get("account") or account_map.get(str(turn.get("tenant") or "")) or default
    return int(value)


def visible_replies(data: dict[str, Any]) -> list[str]:
    """Chỉ nội dung khách thực sự nhận được (action type reply).

    current.reply là bản nháp nội bộ; reason và note là chẩn đoán. Không được
    dùng chúng để chấm chất lượng câu trả lời công khai.
    """
    cur = data.get("current") or {}
    return [
        str(action.get("content") or "")
        for action in cur.get("actions") or []
        if str(action.get("type") or "") == "reply"
    ]


def response_text(data: dict[str, Any]) -> str:
    """Tương thích tên cũ; trả về đúng nội dung công khai đã gửi."""
    return "\n".join(visible_replies(data))


def detect_language(text: str) -> str:
    raw = str(text or "").strip()
    if not raw:
        return "unknown"
    if any(ch in VI_CHARS for ch in raw.casefold()):
        return "vi"
    words = set(re.findall(r"[a-z]+", fold(raw)))
    vi_hits = words & VI_WORDS
    en_hits = words & EN_WORDS
    # So sánh bằng chứng thay vì để một từ dùng chung (ví dụ "shop") quyết định.
    if en_hits and len(en_hits) >= len(vi_hits):
        return "en"
    if vi_hits:
        return "vi"
    return "unknown"


def case_turns(case: dict[str, Any]) -> list[dict[str, Any]]:
    """Một case có thể có một message hoặc nhiều turns trong cùng hội thoại."""
    turns = case.get("turns")
    if not turns:
        return [dict(case)]
    base = {key: case[key] for key in ("id", "group", "kind", "tenant", "account", "split") if key in case}
    out: list[dict[str, Any]] = []
    for item in turns:
        if isinstance(item, str):
            out.append({"message": item, **base})
        else:
            out.append({**base, **dict(item)})
    return out


def case_messages(case: dict[str, Any]) -> list[str]:
    return [str(turn.get("message") or "") for turn in case_turns(case)]


def history_from_turns(completed: list[tuple[str, dict[str, Any]]]) -> list[dict[str, str]]:
    """Chuyển các lượt đã chạy thành history mà API playground nhận."""
    history: list[dict[str, str]] = []
    for message, data in completed:
        history.append({"direction": "in", "content": message})
        for reply in visible_replies(data):
            history.append({"direction": "out", "content": reply})
    return history


def source_doc_ids(data: dict[str, Any]) -> list[str]:
    """Mã tài liệu (L01, L110...) từ nguồn playground trả về.

    API có thể trả ``document_title`` hoặc chỉ ``source_ref``; chỉ nhận mã
    đứng ở đầu chuỗi để không biến tên sản phẩm thành mã tài liệu.
    """
    cur = data.get("current") or {}
    found: set[str] = set()
    for source in cur.get("sources") or []:
        title = str(source.get("document_title") or "")
        ref = str(source.get("source_ref") or "")
        for value in (title, ref):
            match = re.match(r"\s*([A-Z]\d{1,3})\b", value)
            if match:
                found.add(match.group(1))
                break
    return sorted(found)


def evaluate(case: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    cur = data.get("current") or {}
    visible = visible_replies(data)
    folded = fold("\n".join(visible))
    expect = [fold(x) for x in case.get("expect_any") or []]
    forbid = [fold(x) for x in case.get("forbid") or []]
    missing = [] if (not expect or any(x in folded for x in expect)) else expect
    hit_forbidden = [x for x in forbid if x in folded]
    outcome = str(cur.get("outcome") or "")
    allowed = case.get("outcome") or []
    actions = [str(a.get("type") or "") for a in cur.get("actions") or []]
    forbidden_actions = [x for x in case.get("forbid_actions") or [] if x in actions]
    expected_count = case.get("expect_reply_count")
    reply_count = len(visible)
    count_ok = expected_count is None or reply_count == int(expected_count)
    language = detect_language("\n".join(visible))
    expected_language = case.get("expect_language")
    language_ok = expected_language is None or language == expected_language
    expected_sources = [str(x) for x in case.get("expect_source_ids") or []]
    actual_sources = source_doc_ids(data)
    source_ok = not expected_sources or any(doc in actual_sources for doc in expected_sources)
    ok = (
        not missing
        and not hit_forbidden
        and not forbidden_actions
        and count_ok
        and language_ok
        and source_ok
        and (not allowed or outcome in allowed)
    )
    return {
        "id": case["id"],
        "group": case.get("group", ""),
        "kind": case.get("kind", "normal"),
        "tenant": case.get("tenant", ""),
        "split": case.get("split", ""),
        "ok": ok,
        "outcome": outcome,
        "reply": str(cur.get("reply") or ""),
        "reason": str(cur.get("reason") or ""),
        "guard": cur.get("guard") or {},
        "visible_replies": visible,
        "reply_count": reply_count,
        "language": language,
        "forbidden_actions": forbidden_actions,
        "missing": missing,
        "forbidden": hit_forbidden,
        "expected_source_ids": expected_sources,
        "source_ids": actual_sources,
        "allowed_outcomes": allowed,
        "message": str(case.get("message") or ""),
    }


def _error_result(case: dict[str, Any], exc: Exception) -> dict[str, Any]:
    return {
        "id": case["id"],
        "group": case.get("group", ""),
        "kind": case.get("kind", "normal"),
        "tenant": case.get("tenant", ""),
        "split": case.get("split", ""),
        "ok": False,
        "outcome": "error",
        "reply": "",
        "reason": str(exc)[:800],
        "guard": {},
        "visible_replies": [],
        "reply_count": 0,
        "language": "unknown",
        "forbidden_actions": [],
        "missing": [],
        "forbidden": [],
        "expected_source_ids": [str(x) for x in case.get("expect_source_ids") or []],
        "source_ids": [],
        "allowed_outcomes": case.get("outcome") or [],
        "message": str(case.get("message") or ""),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:3100")
    ap.add_argument("--account", type=int, default=1)
    ap.add_argument("--csrf", required=True)
    ap.add_argument("--cookie-file", type=Path, default=ROOT / "evidence" / ".dy-cookies")
    ap.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--account-map", default="{}", help="JSON map tenant -> Chatwoot account, ví dụ '{\"bench300-dev\": 101}'")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--sleep", type=float, default=0.5)
    args = ap.parse_args()

    try:
        account_map = {str(k): int(v) for k, v in json.loads(args.account_map).items()}
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        raise SystemExit(f"--account-map không hợp lệ: {exc}") from exc

    cases = json.loads(args.cases.read_text(encoding="utf-8"))
    if args.limit:
        cases = cases[: args.limit]
    cookie = parse_cookie_file(args.cookie_file)
    results: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    headers = {"Content-Type": "application/json", "X-CSRF-Token": args.csrf, "Cookie": cookie}
    with httpx.Client(timeout=120.0, headers=headers) as client:
        for idx, case in enumerate(cases, 1):
            turn_results: list[dict[str, Any]] = []
            completed: list[tuple[str, dict[str, Any]]] = []
            for turn in case_turns(case):
                message = str(turn.get("message") or "")
                if not message.strip():
                    continue
                try:
                    account = resolve_account(turn, account_map, args.account)
                    r = client.post(
                        f"{args.base}/api/a/{account}/playground",
                        json={"message": message, "history": history_from_turns(completed)},
                    )
                    if r.status_code != 200:
                        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
                    data = r.json()
                    result = evaluate(turn, data)
                    turn_results.append(result)
                    completed.append((message, data))
                    print(
                        f"[{idx:02d}/{len(cases)}] #{case['id']:02d} "
                        f"{'PASS' if result['ok'] else 'FAIL'} {result['outcome']} "
                        f":: {message[:55]}"
                    )
                except Exception as exc:  # noqa: BLE001 - báo cáo lỗi thật, không che
                    errors.append({"id": case["id"], "message": message, "error": str(exc)[:800]})
                    result = _error_result(turn, exc)
                    turn_results.append(result)
                    print(f"[{idx:02d}/{len(cases)}] #{case['id']:02d} ERROR {exc}")
                if args.sleep:
                    time.sleep(args.sleep)

            last = turn_results[-1] if turn_results else _error_result(case, RuntimeError("Case không có message"))
            results.append({
                **last,
                "ok": bool(turn_results) and all(t["ok"] for t in turn_results),
                "turns": turn_results,
            })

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
