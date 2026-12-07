#!/usr/bin/env python3
"""Xuất case kiểm thử chuẩn hoá từ bộ dữ liệu ngoài (không copy dataset gốc).

Ví dụ:
  python scripts/quality/build_external_cases.py \
    --root F:/duyai-ai-testdata/external \
    --out testdata/generated/external_cases.json
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from external_corpus import (
    assert_case_licenses,
    build_bench300_kb,
    load_5cd,
    load_bench300,
    load_empathai,
    validate_source_policies,
)


def _add(cases: list[dict], items: list[dict], limit: int) -> None:
    cases.extend(items[:limit] if limit else items)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("testdata/generated/external_cases.json"))
    ap.add_argument("--kb-out", type=Path, default=Path("testdata/generated/external_kb.json"))
    ap.add_argument("--source", action="append", choices=["bench300", "empath", "5cd"], help="mặc định cả ba")
    ap.add_argument("--limit", type=int, default=0, help="giới hạn mỗi split (0 = tất cả)")
    args = ap.parse_args()

    errors = validate_source_policies()
    if errors:
        print("LỖI CHÍNH SÁCH:", *errors, sep="\n  ")
        return 2
    sources = args.source or ["bench300", "empath", "5cd"]
    cases: list[dict] = []
    kb_docs: list[dict] = []
    if "bench300" in sources:
        for split in ("dev", "acceptance"):
            _add(cases, load_bench300(args.root, split), args.limit)
            kb_docs.extend(build_bench300_kb(args.root, split))
    if "empath" in sources:
        for split in ("dev", "acceptance"):
            _add(cases, load_empathai(args.root, split), args.limit)
    if "5cd" in sources:
        for split in ("dev", "acceptance"):
            _add(cases, load_5cd(args.root, split), args.limit)

    assert_case_licenses(cases)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
    if kb_docs:
        args.kb_out.parent.mkdir(parents=True, exist_ok=True)
        args.kb_out.write_text(json.dumps(kb_docs, ensure_ascii=False, indent=2), encoding="utf-8")

    print(json.dumps({
        "cases": len(cases),
        "by_split": dict(Counter(c["split"] for c in cases)),
        "by_tenant": dict(Counter(c["tenant"] for c in cases)),
        "by_source": dict(Counter(c["source"] for c in cases)),
        "by_format": dict(Counter(c["format"] for c in cases)),
        "kb_documents": len(kb_docs),
        "out": str(args.out),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
