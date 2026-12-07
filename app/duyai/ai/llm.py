"""Gọi mô hình thay mặt một tài khoản: kiểm tra hạn mức trước, ghi nhận token/chi phí sau."""
from __future__ import annotations

import re
from typing import Any

from .. import tenants
from ..billing import usage
from ..providers import registry
from ..providers.base import ImageInput, LLMResult, ProviderError


class BudgetExceeded(RuntimeError):
    def __init__(self, reason: str, pause_auto: bool = False):
        super().__init__(reason)
        self.reason = reason
        self.pause_auto = pause_auto


def chat(tenant: dict[str, Any], messages: list[dict[str, Any]], *, json_mode: bool = False, max_tokens: int = 800,
         temperature: float = 0.2, images: list[ImageInput] | None = None, budget_kind: str = "llm",
         count_ai_message: bool = False) -> LLMResult:
    decision = usage.check(tenant, "image" if images else budget_kind)
    if not decision.ok:
        if decision.pause_auto:
            usage.pause_auto(tenant["id"], decision.reason)
        raise BudgetExceeded(decision.reason, decision.pause_auto)
    provider = registry.get_chat(tenants.provider_key(tenant))
    if images and not getattr(provider, "supports_vision", False):
        raise ProviderError("Mô hình hiện tại không đọc được hình ảnh")
    res = provider.chat(messages, json_mode=json_mode, max_tokens=max_tokens, temperature=temperature, images=images)
    cost = registry.estimate_cost(res.model, res.tokens_in, res.tokens_out)
    usage.record(tenant["id"], tokens_in=res.tokens_in, tokens_out=res.tokens_out, cost_usd=cost,
                 ai_message=count_ai_message, image=bool(images))
    res.raw = {"cost_usd": cost}
    return res


JSON_RETRY_INSTRUCTION = (
    "YÊU CẦU JSON NGHIÊM NGẶT: lần trước phản hồi không phải JSON hợp lệ. Trả về DUY NHẤT một đối tượng JSON hợp lệ, "
    "đúng schema đã yêu cầu và đóng đủ dấu ngoặc; không markdown, không khối ```, không lời giải thích, không thêm văn bản trước/sau JSON."
)
_AUTHORIZATION_RE = re.compile(r"(?i)\b(authorization[\"']?\s*:\s*[\"']?(?:bearer\s+)?)[A-Za-z0-9._~+/=-]{6,}")
_BEARER_RE = re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{6,}")
_SECRET_ASSIGNMENT_RE = re.compile(
    r"(?i)\b((?:api[_-]?key|access[_-]?token|refresh[_-]?token|token|secret|password)[\"']?\s*[:=]\s*[\"']?)[A-Za-z0-9._~+/=-]{6,}")
_OPENAI_KEY_RE = re.compile(r"\bsk-[A-Za-z0-9][A-Za-z0-9._~-]{5,}\b")


def _messages_with_retry_instruction(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = [dict(m) for m in messages]
    for m in out:
        if m.get("role") == "system":
            m["content"] = f"{m.get('content') or ''}\n\n{JSON_RETRY_INSTRUCTION}"
            return out
    return [{"role": "system", "content": JSON_RETRY_INSTRUCTION}, *out]


def _diagnostic_excerpt(text: str, limit: int = 500) -> str:
    cleaned = _AUTHORIZATION_RE.sub(r"\1<redacted>", text or "")
    cleaned = _BEARER_RE.sub(r"\1<redacted>", cleaned)
    cleaned = _SECRET_ASSIGNMENT_RE.sub(r"\1<redacted>", cleaned)
    cleaned = _OPENAI_KEY_RE.sub("sk-<redacted>", cleaned)
    if not cleaned:
        return "(phản hồi rỗng)"
    return cleaned if len(cleaned) <= limit else cleaned[:limit - 3] + "..."


def chat_json(tenant: dict[str, Any], messages: list[dict[str, Any]], **kwargs: Any) -> tuple[dict[str, Any], LLMResult]:
    """Gọi mô hình ở JSON mode; nếu JSON hỏng thì thử lại đúng một lần với chỉ dẫn nghiêm ngặt hơn."""
    kwargs["json_mode"] = True
    res = chat(tenant, messages, **kwargs)
    try:
        return res.json(), res
    except ProviderError:
        pass

    retry = chat(tenant, _messages_with_retry_instruction(messages), **kwargs)
    try:
        return retry.json(), retry
    except ProviderError as e:
        excerpt = _diagnostic_excerpt(retry.text)
        raise ProviderError(
            "JSON invalid after retry (JSON không hợp lệ sau một lần thử lại). Raw excerpt: " + excerpt) from e


def embed(tenant: dict[str, Any], texts: list[str]) -> list[list[float]] | None:
    provider = registry.get_embed()
    if provider is None or not texts:
        return None
    out: list[list[float]] = []
    total_tokens = 0
    for i in range(0, len(texts), 64):
        vecs, tok = provider.embed([t[:8000] for t in texts[i:i + 64]])
        out.extend(vecs)
        total_tokens += tok
    s = registry.get_settings() if hasattr(registry, "get_settings") else None
    model = s.embed_model if s else ""
    cost = registry.estimate_cost(model, total_tokens, 0) if total_tokens else 0.0
    usage.record(tenant["id"], embed_tokens=total_tokens, cost_usd=cost)
    return out


def vision_available(tenant: dict[str, Any]) -> bool:
    return bool(getattr(registry.get_chat(tenants.provider_key(tenant)), "supports_vision", False))
