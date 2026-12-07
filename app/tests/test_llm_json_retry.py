"""Kiểm thử chính sách thử lại một lần khi mô hình trả về JSON không hợp lệ."""
from __future__ import annotations

import json
from typing import Any

import pytest

from duyai.ai import llm, pipeline
from duyai.billing import usage
from duyai.providers import registry
from duyai.providers.base import LLMResult, ProviderError

from .conftest import setup_account

TENANT = {"id": 1, "provider_key_enc": None}
MESSAGES = [{"role": "system", "content": "TASK: test\nTrả về JSON."}, {"role": "user", "content": "Câu hỏi gốc"}]


class ScriptedChat:
    name = "scripted"
    supports_vision = False

    def __init__(self, outputs: list[str | Exception], *, tokens_in: int = 11, tokens_out: int = 7):
        self.outputs = list(outputs)
        self.tokens_in = tokens_in
        self.tokens_out = tokens_out
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResult:
        self.calls.append({"messages": [dict(m) for m in messages], "kwargs": dict(kwargs)})
        if not self.outputs:
            raise AssertionError("ScriptedChat hết dữ liệu trả về")
        out = self.outputs.pop(0)
        if isinstance(out, Exception):
            raise out
        return LLMResult(text=out, tokens_in=self.tokens_in, tokens_out=self.tokens_out, model="fake")


@pytest.fixture()
def usage_records(monkeypatch):
    records = []

    def check_ok(tenant, kind, **kwargs):
        return usage.BudgetDecision(True)

    def record_spy(tenant_id, **kwargs):
        records.append({"tenant_id": tenant_id, **kwargs})

    monkeypatch.setattr(usage, "check", check_ok)
    monkeypatch.setattr(usage, "record", record_spy)
    return records


@pytest.fixture()
def install_chat(monkeypatch):
    def install(provider):
        monkeypatch.setattr(registry, "get_chat", lambda _key=None: provider)
    return install


def test_chat_json_valid_first_try(usage_records, install_chat):
    provider = ScriptedChat(['{"ok": true, "value": 42}'])
    install_chat(provider)

    data, res = llm.chat_json(TENANT, MESSAGES, max_tokens=123)

    assert data == {"ok": True, "value": 42}
    assert len(provider.calls) == 1
    assert provider.calls[0]["kwargs"]["json_mode"] is True
    assert provider.calls[0]["kwargs"]["max_tokens"] == 123
    assert res.tokens_in == 11 and res.tokens_out == 7
    assert res.raw["cost_usd"] == pytest.approx((11 * 1.0 + 7 * 3.0) / 1_000_000)
    assert len(usage_records) == 1
    assert usage_records[0]["tokens_in"] == 11 and usage_records[0]["tokens_out"] == 7


def test_chat_json_invalid_then_valid_retries_once_with_stricter_instruction(usage_records, install_chat):
    provider = ScriptedChat(['đây không phải JSON', '{"ok": true, "retry": 2}'])
    install_chat(provider)
    original_system = MESSAGES[0]["content"]

    data, res = llm.chat_json(TENANT, MESSAGES)

    assert data == {"ok": True, "retry": 2}
    assert len(provider.calls) == 2
    first_prompt = "\n".join(str(m.get("content")) for m in provider.calls[0]["messages"])
    second_prompt = "\n".join(str(m.get("content")) for m in provider.calls[1]["messages"])
    assert llm.JSON_RETRY_INSTRUCTION not in first_prompt
    assert llm.JSON_RETRY_INSTRUCTION in second_prompt
    assert MESSAGES[0]["content"] == original_system  # không làm biến đổi prompt của người gọi
    assert res.tokens_in == 11 and res.tokens_out == 7
    assert len(usage_records) == 2  # cả hai lần gọi mô hình đều được ghi nhận chi phí


def test_chat_json_invalid_twice_raises_with_redacted_truncated_excerpt(usage_records, install_chat):
    secret = "REDACTED_TEST_SECRET"
    api_secret = "REDACTED_TEST_API_KEY"
    bad = ('{"broken": true, "headers": {"Authorization": "Bearer ' + secret + '"}, "api_key": "' + api_secret +
           '", "tail": "' + ("x" * 700))
    provider = ScriptedChat([bad, bad])
    install_chat(provider)

    with pytest.raises(ProviderError) as exc:
        llm.chat_json(TENANT, MESSAGES)

    assert len(provider.calls) == 2
    msg = str(exc.value)
    assert "JSON invalid after retry" in msg
    assert "Raw excerpt:" in msg
    excerpt = msg.rsplit("Raw excerpt:", 1)[1].strip()
    assert len(excerpt) <= 500
    assert secret not in msg
    assert api_secret not in msg
    assert "Bearer " + secret not in msg
    assert "<redacted>" in msg
    assert len(usage_records) == 2


def test_chat_json_budget_exceeded_is_not_retried(monkeypatch, install_chat):
    provider = ScriptedChat(['{"ok": true}'])
    install_chat(provider)
    checks = []

    def over_budget(tenant, kind, **kwargs):
        checks.append(kind)
        return usage.BudgetDecision(False, "Đã hết hạn mức chi phí AI của tháng")

    monkeypatch.setattr(usage, "check", over_budget)

    with pytest.raises(llm.BudgetExceeded):
        llm.chat_json(TENANT, MESSAGES)

    assert provider.calls == []
    assert len(checks) == 1


def test_chat_json_provider_http_error_is_not_retried(usage_records, install_chat):
    provider = ScriptedChat([ProviderError("HTTP 500 từ nhà cung cấp")])
    install_chat(provider)

    with pytest.raises(ProviderError, match="HTTP 500"):
        llm.chat_json(TENANT, MESSAGES)

    assert len(provider.calls) == 1
    assert usage_records == []


def test_pipeline_uses_safe_fallback_status_after_two_invalid_json_attempts(app_client, cw, fake_llm, monkeypatch):
    api, tenant, inbox = setup_account(app_client, cw, 900, "json-retry@shop.vn", mode="auto")
    original_chat = fake_llm.chat
    reply_calls = []

    def invalid_reply(messages, **kwargs):
        system = "\n".join(str(m.get("content")) for m in messages if m.get("role") == "system")
        if "TASK: reply" in system:
            reply_calls.append([dict(m) for m in messages])
            return LLMResult(text='{"reply": "câu trả lời bị cắt", ', tokens_in=5, tokens_out=5, model="fake")
        return original_chat(messages, **kwargs)

    monkeypatch.setattr(fake_llm, "chat", invalid_reply)

    out = pipeline.simulate(tenant, "Đệm hơi Intex 1m5 x 2m giá bao nhiêu?")

    assert len(reply_calls) == 2
    assert llm.JSON_RETRY_INSTRUCTION in json.dumps(reply_calls[1], ensure_ascii=False)
    assert out["outcome"] == "handoff"
    assert "Mô hình AI gặp lỗi" in out["reason"]
    assert all("câu trả lời bị cắt" not in str(a.get("content")) for a in out["actions"])
    assert any("đã chuyển cho nhân viên" in str(a.get("content")) for a in out["actions"])
    step10 = next(s for s in out["steps"] if s["n"] == 10)
    assert step10["ok"] is False
    assert "JSON invalid after retry" in step10["detail"]
