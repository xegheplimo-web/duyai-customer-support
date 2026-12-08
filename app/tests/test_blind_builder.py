from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "build_blind_cases", ROOT / "scripts" / "quality" / "build_blind_cases.py"
)
assert SPEC and SPEC.loader
builder = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(builder)


def _write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")


def test_builder_only_uses_documents_outside_current_splits(tmp_path: Path) -> None:
    root = tmp_path
    _write_jsonl(
        root / "questions" / "questions.jsonl",
        [
            {
                "qid": "q-old",
                "question": "Câu hỏi cũ",
                "answer": "Đáp án cũ",
                "answerable": True,
                "evidence": [{"doc_id": "L01", "page": 1, "quote": "cũ"}],
            },
            {
                "qid": "q-new",
                "question": "Câu hỏi mới",
                "answer": "Đáp án mới",
                "answerable": True,
                "evidence": [{"doc_id": "L200", "page": 2, "quote": "mới"}],
            },
            {
                "qid": "q-mixed",
                "question": "Câu hỏi trộn",
                "answer": "Đáp án trộn",
                "answerable": True,
                "evidence": [
                    {"doc_id": "L01", "page": 1, "quote": "cũ"},
                    {"doc_id": "L201", "page": 1, "quote": "mới"},
                ],
            },
        ],
    )
    _write_jsonl(
        root / "pages.jsonl",
        [
            {"doc_id": "L01", "page": 1, "text": "Nội dung cũ"},
            {"doc_id": "L200", "page": 2, "text": "Nội dung mới"},
            {"doc_id": "L201", "page": 1, "text": "Nội dung khác"},
        ],
    )

    cases, kb = builder.build(root, count=10)

    assert [case["qid"] for case in cases] == ["q-new"]
    assert cases[0]["expect_source_ids"] == ["L200"]
    assert {doc["doc_id"] for doc in kb} == {"L200"}


def test_builder_does_not_mix_current_docs_into_blind_evidence(tmp_path: Path) -> None:
    _write_jsonl(
        tmp_path / "questions" / "questions.jsonl",
        [
            {
                "qid": "q-mixed",
                "question": "Câu hỏi trộn",
                "answer": "Đáp án",
                "answerable": True,
                "evidence": [
                    {"doc_id": "L02", "page": 1, "quote": "dev"},
                    {"doc_id": "L201", "page": 1, "quote": "blind"},
                ],
            }
        ],
    )
    _write_jsonl(
        tmp_path / "pages.jsonl",
        [
            {"doc_id": "L02", "page": 1, "text": "dev"},
            {"doc_id": "L201", "page": 1, "text": "blind"},
        ],
    )

    cases, kb = builder.build(tmp_path, count=10)

    assert cases == []
    assert kb == []
