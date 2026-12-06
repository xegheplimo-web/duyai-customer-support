"""Gọi mô hình thay mặt một tài khoản: kiểm tra hạn mức trước, ghi nhận token/chi phí sau."""
from __future__ import annotations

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
