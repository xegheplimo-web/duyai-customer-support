"""Hợp đồng dữ liệu kiểm thử bên ngoài (license-gated, tách dev/acceptance)."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTERNAL_ROOT = Path(os.environ.get("DUYAI_EXTERNAL_DATA_DIR", ROOT / "testdata" / "external"))

SPEC = importlib.util.spec_from_file_location("external_corpus", ROOT / "scripts" / "quality" / "external_corpus.py")
assert SPEC and SPEC.loader
corpus = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = corpus
SPEC.loader.exec_module(corpus)

needs_data = pytest.mark.skipif(not (EXTERNAL_ROOT / "vn-enterprise-rag-bench300" / "questions" / "questions.jsonl").exists(),
                                reason="chưa tải bộ dữ liệu ngoài; đặt DUYAI_EXTERNAL_DATA_DIR")


def test_only_approved_commercial_sources_are_downloadable() -> None:
    approved = corpus.approved_sources()
    assert {s.key for s in approved} == {"bench300", "5cd", "empath", "nrl_ocr"}
    assert all(s.commercial_ok and s.status == "approved" for s in approved)

    excluded = {s.key: s for s in corpus.SOURCE_POLICIES if s.status != "approved"}
    assert "csconda" in excluded and excluded["csconda"].commercial_ok is False
    assert "viedococr" in excluded and excluded["viedococr"].gated is True
    assert "voer" in excluded


@needs_data
def test_bench300_dev_and_acceptance_are_separate_knowledge_bases() -> None:
    dev = corpus.load_bench300(EXTERNAL_ROOT, "dev")
    acceptance = corpus.load_bench300(EXTERNAL_ROOT, "acceptance")

    assert len(dev) >= 50 and len(acceptance) >= 40
    assert {c["tenant"] for c in dev} == {"bench300-dev"}
    assert {c["tenant"] for c in acceptance} == {"bench300-acceptance"}
    assert not ({c["id"] for c in dev} & {c["id"] for c in acceptance})

    dev_docs = {e["doc_id"] for c in dev for e in c["evidence"]}
    acc_docs = {e["doc_id"] for c in acceptance for e in c["evidence"]}
    assert dev_docs == set(corpus.BENCH300_DEV_DOCS)
    assert acc_docs == set(corpus.BENCH300_ACCEPTANCE_DOCS)
    assert not (dev_docs & acc_docs)

    for case in dev + acceptance:
        assert case["question"]
        assert "reference_answer" in case
        assert case["source"] == "daudaudinang/vn-enterprise-rag-bench300"
        assert case["license"] == "CC-BY-SA-4.0"
        assert case["split"] in {"dev", "acceptance"}
        assert case["scenario"] and case["difficulty"] and case["format"]
        assert case["evidence"]


@needs_data
def test_bench300_conversion_preserves_questions_answers_and_evidence() -> None:
    cases = corpus.load_bench300(EXTERNAL_ROOT, "dev")
    raw = {}
    questions = EXTERNAL_ROOT / "vn-enterprise-rag-bench300" / "questions" / "questions.jsonl"
    for line in questions.read_text(encoding="utf-8").splitlines():
        if line.strip():
            item = json.loads(line)
            raw[item["qid"]] = item

    for case in cases:
        qid = case["id"].split(":", 1)[1]
        original = raw[qid]
        assert case["question"] == original["question"]
        assert case["reference_answer"] == original["answer"]
        assert case["answerable"] is bool(original["answerable"])
        assert case["evidence"] == [{"doc_id": e["doc_id"], "page": e["page"]} for e in original["evidence"]]


@needs_data
def test_bench300_kb_material_is_page_marked_and_does_not_cross_splits() -> None:
    docs = corpus.build_bench300_kb(EXTERNAL_ROOT, "dev")
    assert docs
    assert {d["doc_id"] for d in docs} == set(corpus.BENCH300_DEV_DOCS)
    assert all(d["tenant"] == "bench300-dev" for d in docs)
    assert all("[[L" in d["content"] for d in docs)
    assert all(d["doc_id"] not in corpus.BENCH300_ACCEPTANCE_DOCS for d in docs)


@needs_data
def test_empathai_reference_answers_and_official_splits_are_preserved() -> None:
    dev = corpus.load_empathai(EXTERNAL_ROOT, "dev")
    acceptance = corpus.load_empathai(EXTERNAL_ROOT, "acceptance")
    assert len(dev) >= 100 and len(acceptance) >= 100
    assert not ({c["id"] for c in dev} & {c["id"] for c in acceptance})
    for case in dev[:20] + acceptance[:20]:
        assert case["question"]
        assert case["reference_answer"]
        if case["source_file"].startswith("dpo_"):
            assert case["rejected_reference"]
            assert case["reference_answer"] != case["rejected_reference"]
        assert case["license"] == "MIT"
        assert case["split"] in {"dev", "acceptance"}


@needs_data
def test_5cd_keeps_complete_multi_turn_conversations_with_reference_replies() -> None:
    cases = corpus.load_5cd(EXTERNAL_ROOT, "dev")
    assert cases
    for case in cases[:20]:
        assert case["turns"]
        assert all(t["message"] for t in case["turns"])
        assert all("reference_reply" in t for t in case["turns"])
        assert case["license"] == "Apache-2.0"
        assert case["tenant"] == "commerce-dev"


@needs_data
def test_ocr_source_keeps_ground_truth_text_and_image_file() -> None:
    docs = corpus.load_ocr_documents(EXTERNAL_ROOT)
    assert len(docs) >= 10
    for doc in docs:
        assert doc["reference_text"].strip()
        assert Path(doc["file"]).exists()
        assert doc["license"] in {"CC0-1.0", "Public Domain"}
        assert doc["commercial_ok"] is True


@needs_data
def test_scanned_external_image_can_be_ocr_checked() -> None:
    import shutil

    from app.duyai.knowledge import extractors

    if not shutil.which("tesseract"):
        pytest.skip("chưa cài Tesseract trên máy này")
    image = EXTERNAL_ROOT / "nrl-ocr" / "receipt" / "synth_receipt_00_00_p1.png"
    segments = extractors.extract("image", image.read_bytes())
    assert segments and segments[0].image
    text = extractors.ocr(segments[0].image or b"")
    assert isinstance(text, str) and len(text.strip()) >= 20, text


@needs_data
def test_bench300_seeded_tenants_retrieve_their_own_documents(app_client, cw) -> None:
    from duyai.web.app import create_app
    from fastapi.testclient import TestClient

    from .conftest import run_jobs, setup_account

    dev_docs = {d["doc_id"]: d for d in corpus.build_bench300_kb(EXTERNAL_ROOT, "dev")}
    acc_docs = {d["doc_id"]: d for d in corpus.build_bench300_kb(EXTERNAL_ROOT, "acceptance")}
    dev_api, _, _ = setup_account(app_client, cw, 901, "bench-dev@shop.vn")
    r = dev_api.post("/kb/text", json={"title": dev_docs["L114"]["title"], "content": dev_docs["L114"]["content"]})
    assert r.status_code == 200, r.text
    with TestClient(create_app(), base_url="http://testserver") as acc_client:
        acc_api, _, _ = setup_account(acc_client, cw, 902, "bench-acc@shop.vn")
        r = acc_api.post("/kb/text", json={"title": acc_docs["L100"]["title"], "content": acc_docs["L100"]["content"]})
        assert r.status_code == 200, r.text
        assert run_jobs() >= 2

        # Hai TestClient giữ cookie riêng, tương đương hai trình duyệt của hai tenant.
        dev = dev_api.get("/kb/search", params={"q": "Bảo hiểm xã hội"}).json()["results"]
        acc = acc_api.get("/kb/search", params={"q": "SOP-VH-07"}).json()["results"]
    assert any("L114" in str(x.get("document_title") or "") for x in dev), dev
    assert any("L100" in str(x.get("document_title") or "") for x in acc), acc
    # Tenant dev không được thấy tài liệu chỉ có trong tenant acceptance.
    assert not any("L100" in str(x.get("document_title") or "") for x in dev), dev


@needs_data
@pytest.mark.skipif(os.environ.get("DUYAI_RUN_EXTERNAL_FULL") != "1", reason="bật DUYAI_RUN_EXTERNAL_FULL=1 để chạy 149 câu RAG")
def test_bench300_full_retrieval_benchmark(app_client, cw) -> None:
    """Benchmark retrieval thật trên 149 câu, hai tenant doc-dev/doc-acceptance."""
    from contextlib import ExitStack

    from duyai.web.app import create_app
    from fastapi.testclient import TestClient

    from .conftest import run_jobs, setup_account

    with ExitStack() as stack:
        split_clients = {}
        for account_id, email, split in ((911, "bench-full-dev@shop.vn", "dev"), (912, "bench-full-acc@shop.vn", "acceptance")):
            client = app_client if split == "dev" else stack.enter_context(TestClient(create_app(), base_url="http://testserver"))
            api, _, _ = setup_account(client, cw, account_id, email)
            for doc in corpus.build_bench300_kb(EXTERNAL_ROOT, split):
                r = api.post("/kb/text", json={"title": doc["title"], "content": doc["content"]})
                assert r.status_code == 200, r.text
            split_clients[split] = (client, api)
        assert run_jobs() >= 10

        metrics = {}
        for split, (client, api) in split_clients.items():
            cases = corpus.load_bench300(EXTERNAL_ROOT, split)
            hits = 0
            page_hits = 0
            reciprocal = 0.0
            misses = []
            for case in cases:
                results = api.get("/kb/search", params={"q": case["question"]}).json()["results"]
                titles = [str(x.get("document_title") or "") for x in results]
                expected = set(case["expect_source_ids"])
                rank = next((i for i, title in enumerate(titles, 1) if any(doc in title for doc in expected)), 0)
                if rank:
                    hits += 1
                    reciprocal += 1.0 / rank
                    page_markers = [f"[[{doc} page {ev['page']}]]" for ev in case["evidence"]
                                    if ev.get("page") is not None for doc in [ev["doc_id"]]]
                    joined = "\n".join(str(x.get("text") or "") for x in results)
                    if any(marker in joined for marker in page_markers):
                        page_hits += 1
                else:
                    misses.append(case["id"])
            metrics[split] = {
                "cases": len(cases),
                "doc_hit": hits,
                "doc_hit_rate": round(hits / len(cases), 4) if cases else 0.0,
                "mrr": round(reciprocal / len(cases), 4) if cases else 0.0,
                "page_hit": page_hits,
                "page_hit_rate": round(page_hits / len(cases), 4) if cases else 0.0,
                "misses": misses[:5],
            }
        print(json.dumps(metrics, ensure_ascii=False, indent=2))
        # Đây là retrieval regression floor trên text đã trích xuất, không phải
        # quality gate production: chặn hồi quy indexing/retrieval ở mức sàn 70%.
        assert all(m["doc_hit_rate"] >= 0.70 for m in metrics.values()), metrics


def test_quality_runner_supports_external_source_assertions() -> None:
    spec = importlib.util.spec_from_file_location("run_ai_quality", ROOT / "scripts" / "quality" / "run_ai_quality.py")
    assert spec and spec.loader
    runner = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(runner)
    data = {
        "current": {
            "outcome": "sent",
            "actions": [{"type": "reply", "content": "Theo tài liệu, hạn mức là 10%."}],
            "sources": [{"document_title": "L01 — Hướng dẫn tài chính", "source_ref": "trang 193"}],
        }
    }
    good = {"id": 1, "message": "hạn mức?", "expect_source_ids": ["L01"], "outcome": ["sent"]}
    bad = {"id": 2, "message": "hạn mức?", "expect_source_ids": ["L99"], "outcome": ["sent"]}
    assert runner.evaluate(good, data)["ok"] is True
    assert runner.evaluate(bad, data)["ok"] is False
