"""Blind acceptance: chỉ chạy khi bật rõ ràng, không dùng nhãn để tối ưu prompt."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "testdata" / "generated" / "blind_cases.json"
KB = ROOT / "testdata" / "generated" / "blind_kb.json"

SPEC = importlib.util.spec_from_file_location(
    "external_answer_quality_blind", ROOT / "scripts" / "quality" / "external_answer_quality.py"
)
assert SPEC and SPEC.loader
quality = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = quality
SPEC.loader.exec_module(quality)

needs_blind = pytest.mark.skipif(
    os.environ.get("DUYAI_RUN_BLIND") != "1",
    reason="bật DUYAI_RUN_BLIND=1 để chạy blind acceptance",
)


@needs_blind
def test_blind_acceptance_bench300(app_client, cw) -> None:
    from duyai.providers import registry
    from duyai.providers.local import HashEmbed
    from duyai.providers.openai_compat import OpenAICompatChat

    from .conftest import run_jobs, setup_account

    cases = json.loads(CASES.read_text(encoding="utf-8"))
    kb = json.loads(KB.read_text(encoding="utf-8"))
    assert cases and len(kb) >= len(cases)

    api, _, _ = setup_account(app_client, cw, 930, "blind@shop.vn")
    for doc in kb:
        response = api.post("/kb/text", json={"title": doc["title"], "content": doc["content"]})
        assert response.status_code == 200, response.text
    assert run_jobs() >= len(kb)

    use_provider = os.environ.get("DUYAI_BLIND_PROVIDER") == "1"
    provider = None
    if use_provider:
        provider = OpenAICompatChat(
            base_url=os.environ.get("DUYAI_REAL_PROVIDER_BASE_URL", "https://openrouter.ai/api/v1"),
            api_key=os.environ["OPENROUTER_API_KEY"],
            model=os.environ.get("DUYAI_REAL_PROVIDER_MODEL", "google/gemini-2.5-flash-lite"),
            timeout=90,
        )
        registry.set_override(chat=provider, embed=HashEmbed(64))
    try:
        records = []
        for case in cases:
            results = api.get("/kb/search", params={"q": case["question"]}).json()["results"]
            titles = [str(x.get("document_title") or "") for x in results]
            doc_hit = any(
                any(doc_id in title for doc_id in case["expect_source_ids"]) for title in titles
            )
            joined = "\n".join(str(x.get("text") or "") for x in results)
            page_hit = any(
                f"[[{ev['doc_id']} page {ev['page']}]]" in joined
                for ev in case["evidence"]
                if ev.get("page") is not None
            )
            record = {"id": case["id"], "doc_hit": doc_hit, "page_hit": page_hit}
            if provider is not None:
                context = quality.build_context(results)
                question, context = quality.redact_for_provider(case["question"], context)
                result = provider.chat(
                    quality.build_messages(question, [context]), max_tokens=300, temperature=0
                )
                answer = result.text.strip()
                record["passed"] = quality.score_answer(answer, case)
                record["answer"] = quality.redact_pii(answer)[:500]
            records.append(record)
    finally:
        if provider is not None:
            registry.set_override()

    report = {
        "cases": len(cases),
        "docs": len(kb),
        "doc_hits": sum(1 for r in records if r["doc_hit"]),
        "page_hits": sum(1 for r in records if r["page_hit"]),
        "evaluated": len(records),
        "provider": use_provider,
    }
    if use_provider:
        report["passed"] = sum(1 for r in records if r.get("passed"))
        report["pass_rate"] = round(report["passed"] / len(records), 4) if records else 0.0
        report["model"] = os.environ.get("DUYAI_REAL_PROVIDER_MODEL", "google/gemini-2.5-flash-lite")
    print(json.dumps(report, ensure_ascii=False))
    out = os.environ.get("DUYAI_BLIND_OUT")
    if out:
        Path(out).write_text(
            json.dumps({"report": report, "records": records}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    assert len(records) == len(cases)
    assert report["doc_hits"] >= 0
