"""Tạo blind acceptance từ tài liệu bench300 chưa dùng cho dev/acceptance.

Không in câu hỏi/đáp án ra terminal. Chỉ in thống kê để tránh vô tình dùng nhãn
trong lúc còn đang thiết kế phép đo.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

CURRENT_DOCS = frozenset({"L01", "L02", "L03", "L05", "L06", "L10", "L100", "L105", "L110", "L114"})


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def build(root: Path, count: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    questions = _load_jsonl(root / "questions" / "questions.jsonl")
    pages_by_doc: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for page in _load_jsonl(root / "pages.jsonl"):
        pages_by_doc[str(page["doc_id"])].append(page)

    candidates: list[tuple[str, dict[str, Any]]] = []
    for row in questions:
        if not row.get("answerable") or not str(row.get("question") or "").strip():
            continue
        if not str(row.get("answer") or "").strip():
            continue
        evidence = [e for e in (row.get("evidence") or []) if isinstance(e, dict)]
        if not evidence or len(evidence) > 3:
            continue
        docs = {str(e.get("doc_id")) for e in evidence}
        if not docs or docs & CURRENT_DOCS or not docs <= set(pages_by_doc):
            continue
        qid = str(row.get("qid") or "")
        if not qid:
            continue
        candidates.append((qid, row))

    candidates.sort(key=lambda pair: pair[0])
    chosen: list[dict[str, Any]] = []
    used_docs: set[str] = set()
    for _, row in candidates:
        docs = {str(e.get("doc_id")) for e in row["evidence"]}
        if docs & used_docs:
            continue
        chosen.append(row)
        used_docs |= docs
        if len(chosen) >= count:
            break

    cases: list[dict[str, Any]] = []
    for row in chosen:
        evidence = [
            {
                "doc_id": str(e["doc_id"]),
                "page": int(e["page"]) if e.get("page") is not None else None,
                "quote": str(e.get("quote") or ""),
            }
            for e in row["evidence"]
        ]
        cases.append(
            {
                "id": f"blind:{row['qid']}",
                "group": "blind",
                "kind": "bench300",
                "tenant": "bench300-blind",
                "split": "blind",
                "message": "",
                "question": str(row["question"]),
                "reference_answer": str(row["answer"]),
                "answerable": True,
                "expect_any": [],
                "expect_language": "vi",
                "expect_source_ids": sorted({e["doc_id"] for e in evidence}),
                "expect_pages": evidence,
                "evidence": evidence,
                "acceptable_docs": [str(x) for x in (row.get("acceptable_docs") or [])],
                "hard_negatives": [str(x) for x in (row.get("hard_negatives") or [])],
                "domain": "doanh_nghiep",
                "format": "text",
                "difficulty": str(row.get("category") or ""),
                "scenario": str(row.get("retrieval_type") or ""),
                "form": str(row.get("form") or ""),
                "retrieval_type": str(row.get("retrieval_type") or ""),
                "source": "daudaudinang/vn-enterprise-rag-bench300",
                "source_url": "https://huggingface.co/datasets/daudaudinang/vn-enterprise-rag-bench300",
                "license": "CC-BY-SA-4.0",
                "source_file": str(row.get("source_file") or ""),
                "qid": str(row["qid"]),
            }
        )

    kb = []
    for doc_id in sorted(used_docs):
        pages = sorted(pages_by_doc[doc_id], key=lambda p: int(p["page"]))
        content = "\n\n".join(f"[[{doc_id} page {int(p['page'])}]]\n{p['text']}" for p in pages)
        kb.append(
            {
                "tenant": "bench300-blind",
                "split": "blind",
                "doc_id": doc_id,
                "title": f"Tài liệu blind {doc_id}",
                "format": "text",
                "content": content,
            }
        )
    return cases, kb


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path("F:/duyai-ai-testdata/external/vn-enterprise-rag-bench300"))
    parser.add_argument("--out-cases", type=Path, default=Path("testdata/generated/blind_cases.json"))
    parser.add_argument("--out-kb", type=Path, default=Path("testdata/generated/blind_kb.json"))
    parser.add_argument("--count", type=int, default=30)
    args = parser.parse_args()

    cases, kb = build(args.root, args.count)
    args.out_cases.parent.mkdir(parents=True, exist_ok=True)
    args.out_cases.write_text(json.dumps(cases, ensure_ascii=False, indent=2), encoding="utf-8")
    args.out_kb.write_text(json.dumps(kb, ensure_ascii=False, indent=2), encoding="utf-8")
    digest = hashlib.sha256(args.out_cases.read_bytes()).hexdigest()[:12]
    print(json.dumps({"cases": len(cases), "docs": len(kb), "case_sha256": digest}, ensure_ascii=False))


if __name__ == "__main__":
    main()
