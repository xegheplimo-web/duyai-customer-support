"""Đo answer quality trên ngữ cảnh retrieval thật; không gửi PII ra provider."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from contextlib import ExitStack
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
EXTERNAL_ROOT = Path(os.environ.get("DUYAI_EXTERNAL_DATA_DIR", "F:/duyai-ai-testdata/external"))
SPEC = importlib.util.spec_from_file_location(
    "external_answer_quality", ROOT / "scripts" / "quality" / "external_answer_quality.py"
)
assert SPEC and SPEC.loader
quality = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = quality
SPEC.loader.exec_module(quality)

CORPUS_SPEC = importlib.util.spec_from_file_location(
    "external_corpus_for_answer", ROOT / "scripts" / "quality" / "external_corpus.py"
)
assert CORPUS_SPEC and CORPUS_SPEC.loader
corpus = importlib.util.module_from_spec(CORPUS_SPEC)
sys.modules[CORPUS_SPEC.name] = corpus
CORPUS_SPEC.loader.exec_module(corpus)


def test_build_messages_uses_context_and_question_without_reference_answer() -> None:
    case = {
        "question": "Hạn mức dự phòng là bao nhiêu?",
        "reference_answer": "10%",
    }
    messages = quality.build_messages(case["question"], ["Trang 193: trích lập 10%."])

    joined = "\n".join(m["content"] for m in messages)
    assert case["question"] in joined
    assert "10%" in joined  # context có số liệu, không phải nhãn đáp án
    assert "reference_answer" not in joined


def test_build_messages_marks_untrusted_context_as_data() -> None:
    messages = quality.build_messages("Câu hỏi", ["Ngữ cảnh"])
    system = messages[0]["content"].lower()
    assert "ngữ cảnh" in system
    assert "không" in system and "chỉ" in system


def test_score_answer_accepts_expected_value_and_rejects_wrong_value() -> None:
    case = {"reference_answer": "45 ngày", "expect_any": ["45 ngày"], "answerable": True}
    assert quality.score_answer("Thời gian thử việc là 45 ngày.", case) is True
    assert quality.score_answer("Thời gian thử việc là 30 ngày.", case) is False


def test_score_answer_accepts_diacritic_folded_reference() -> None:
    case = {"reference_answer": "45 ngày", "expect_any": [], "answerable": True}
    assert quality.score_answer("Thoi gian thu viec la 45 ngay.", case) is True


def test_score_answer_requires_abstention_for_unanswerable_case() -> None:
    case = {"reference_answer": "", "expect_any": [], "answerable": False}
    assert quality.score_answer("Không tìm thấy thông tin trong tài liệu.", case) is True
    assert quality.score_answer("Giá là 100.000đ.", case) is False


needs_data = pytest.mark.skipif(
    not (EXTERNAL_ROOT / "vn-enterprise-rag-bench300" / "questions" / "questions.jsonl").exists(),
    reason="chưa tải dữ liệu ngoài; đặt DUYAI_EXTERNAL_DATA_DIR",
)
needs_provider = pytest.mark.skipif(
    os.environ.get("DUYAI_REAL_PROVIDER") != "1" or not os.environ.get("OPENROUTER_API_KEY"),
    reason="cần DUYAI_REAL_PROVIDER=1 và OPENROUTER_API_KEY để gọi provider thật",
)


@needs_data
@needs_provider
def test_openrouter_answer_quality_on_bench300(app_client, cw) -> None:
    """149 câu, retrieval thật trong app, provider thật, PII đã che trước khi gửi."""
    from duyai.providers import registry
    from duyai.providers.local import HashEmbed
    from duyai.providers.openai_compat import OpenAICompatChat
    from duyai.web.app import create_app
    from fastapi.testclient import TestClient

    from .conftest import run_jobs, setup_account

    api_key = os.environ["OPENROUTER_API_KEY"]
    base_url = os.environ.get("DUYAI_REAL_PROVIDER_BASE_URL", "https://openrouter.ai/api/v1")
    model = os.environ.get("DUYAI_REAL_PROVIDER_MODEL", "google/gemini-2.5-flash-lite")
    limit = int(os.environ.get("DUYAI_REAL_PROVIDER_LIMIT", "0") or 0)
    real_chat = OpenAICompatChat(base_url=base_url, api_key=api_key, model=model, timeout=90)

    cases = []
    apis = {}
    with ExitStack() as stack:
        for account_id, email, split in (
            (921, "real-dev@shop.vn", "dev"),
            (922, "real-acc@shop.vn", "acceptance"),
        ):
            client = app_client if split == "dev" else stack.enter_context(
                TestClient(create_app(), base_url="http://testserver")
            )
            api, _, _ = setup_account(client, cw, account_id, email)
            for doc in corpus.build_bench300_kb(EXTERNAL_ROOT, split):
                response = api.post("/kb/text", json={"title": doc["title"], "content": doc["content"]})
                assert response.status_code == 200, response.text
            apis[split] = api
            cases.extend(corpus.load_bench300(EXTERNAL_ROOT, split))
        assert run_jobs() >= 10
        if limit:
            cases = cases[:limit]

        records = []
        errors = []
        retrieval_hits = 0
        page_hits = 0
        registry.set_override(chat=real_chat, embed=HashEmbed(64))
        try:
            for case in cases:
                results = apis[case["split"]].get("/kb/search", params={"q": case["question"]}).json()["results"]
                titles = [str(x.get("document_title") or "") for x in results]
                expected_docs = set(case["expect_source_ids"])
                doc_hit = any(any(doc in title for doc in expected_docs) for title in titles)
                retrieval_hits += int(doc_hit)
                joined = "\n".join(str(x.get("text") or "") for x in results)
                page_markers = [f"[[{ev['doc_id']} page {ev['page']}]]" for ev in case["evidence"] if ev.get("page") is not None]
                page_hit = any(marker in joined for marker in page_markers)
                page_hits += int(page_hit)
                context = quality.build_context(results)
                question, context = quality.redact_for_provider(case["question"], context)
                if not context.strip():
                    errors.append({"id": case["id"], "error": "empty_context"})
                    continue
                try:
                    result = real_chat.chat(
                        quality.build_messages(question, [context]), max_tokens=300, temperature=0
                    )
                except Exception as exc:  # noqa: BLE001 - lỗi provider phải hiện trong report
                    errors.append({"id": case["id"], "error": str(exc)[:300]})
                    continue
                answer = result.text.strip()
                passed = quality.score_answer(answer, case)
                records.append(
                    {
                        "id": case["id"],
                        "split": case["split"],
                        "retrieval_doc_hit": doc_hit,
                        "retrieval_page_hit": page_hit,
                        "passed": passed,
                        "answer": quality.redact_pii(answer)[:500],
                        "tokens_in": result.tokens_in,
                        "tokens_out": result.tokens_out,
                    }
                )
        finally:
            registry.set_override()

    passed = sum(1 for record in records if record["passed"])
    report = {
        "model": model,
        "cases": len(cases),
        "evaluated": len(records),
        "passed": passed,
        "pass_rate": round(passed / len(records), 4) if records else 0.0,
        "retrieval_doc_hits": retrieval_hits,
        "retrieval_page_hits": page_hits,
        "errors": errors[:20],
        "error_count": len(errors),
        "records": records,
    }
    print(json.dumps({k: report[k] for k in ("model", "cases", "evaluated", "passed", "pass_rate", "retrieval_doc_hits", "retrieval_page_hits", "error_count")}, ensure_ascii=False))
    out = os.environ.get("DUYAI_REAL_PROVIDER_OUT")
    if out:
        Path(out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    assert len(records) == len(cases), f"provider errors: {errors[:3]}"
    assert not errors, f"provider errors: {errors[:3]}"
    assert report["evaluated"] == report["cases"], report
    if os.environ.get("DUYAI_REAL_PROVIDER_REQUIRE_PASS"):
        assert report["pass_rate"] >= float(os.environ["DUYAI_REAL_PROVIDER_REQUIRE_PASS"]), report
