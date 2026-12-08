"""Audit dữ liệu ngoài trước khi commit: license, PII và gold leakage."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "audit_external_corpus", ROOT / "scripts" / "quality" / "audit_external_corpus.py"
)
assert SPEC and SPEC.loader
audit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = audit
SPEC.loader.exec_module(audit)


def test_find_pii_classifies_and_masks_values() -> None:
    text = "CCCD: 024099999999; SĐT: 0986 839 539; email: a@b.com; MST 0109876543"
    findings = audit.find_pii(text)

    types = {f["type"] for f in findings}
    assert {"cccd", "phone", "email", "tax"} <= types
    assert all("024099999999" not in f["value"] for f in findings if f["type"] == "cccd")
    assert all(f["value"] for f in findings)


def test_redact_pii_removes_raw_values_before_sending_to_provider() -> None:
    text = "Email: khach@example.com; SĐT: 0986 839 539; MST: 0109876543"

    redacted = audit.redact_pii(text)

    assert "khach@example.com" not in redacted
    assert "0986 839 539" not in redacted
    assert "0109876543" not in redacted
    assert "[REDACTED:" in redacted


def test_find_gold_leakage_detects_doc_and_question_overlap() -> None:
    dev = [
        {"id": "d1", "question": "Hạn mức là bao nhiêu?", "evidence": [{"doc_id": "L01", "page": 1}]},
        {"id": "d2", "question": "Quy trình nghỉ phép?", "evidence": [{"doc_id": "L02", "page": 2}]},
    ]
    acc = [
        {"id": "a1", "question": "  hạn mức là bao nhiêu? ", "evidence": [{"doc_id": "L03", "page": 1}]},
        {"id": "a2", "question": "Giá niêm yết?", "evidence": [{"doc_id": "L01", "page": 9}]},
    ]

    report = audit.find_gold_leakage(dev, acc)

    assert report["doc_overlap"] == ["L01"]
    assert report["question_exact"] == [{"dev_id": "d1", "acc_id": "a1"}]


def test_manifest_audit_rejects_missing_license(tmp_path: Path) -> None:
    manifest = {
        "sources": {
            "bench300": {
                "status": "approved",
                "commercial_ok": True,
                "files": {},
            }
        }
    }
    (tmp_path / "manifest.generated.json").write_text(
        __import__("json").dumps(manifest), encoding="utf-8"
    )

    errors = audit.audit_manifest(tmp_path)

    assert any("license" in e.lower() or "giấy phép" in e.lower() for e in errors)


@pytest.mark.skipif(
    not (Path("F:/duyai-ai-testdata/external") / "manifest.generated.json").exists(),
    reason="chưa tải dữ liệu ngoài",
)
def test_external_corpus_audit_has_no_license_or_split_leak() -> None:
    report = audit.audit_external_root(Path("F:/duyai-ai-testdata/external"))

    assert report["license"]["ok"] is True, report["license"]
    assert report["gold_leakage"]["doc_overlap"] == []
    assert report["gold_leakage"]["question_exact"] == []
    assert report["status"] in {"pass", "review"}
