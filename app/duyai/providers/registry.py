"""Chọn nhà cung cấp mô hình theo cấu hình. Đổi mô hình = đổi biến môi trường, không sửa mã."""
from __future__ import annotations

from typing import Any

from ..config import get_settings
from .anthropic import AnthropicChat
from .base import ChatProvider, EmbedProvider
from .local import FakeChat, HashEmbed
from .openai_compat import OpenAICompatChat, OpenAICompatEmbed

_override: dict[str, Any] = {}


def set_override(chat: ChatProvider | None = None, embed: EmbedProvider | None = None) -> None:
    """Dùng trong kiểm thử: thay nhà cung cấp bằng bản giả lập."""
    _override.clear()
    if chat is not None:
        _override["chat"] = chat
    if embed is not None:
        _override["embed"] = embed


def get_chat(tenant_api_key: str | None = None) -> ChatProvider:
    if "chat" in _override:
        return _override["chat"]
    s = get_settings()
    key = tenant_api_key or s.llm_api_key
    if s.llm_provider == "fake":
        return FakeChat()
    if s.llm_provider == "anthropic":
        return AnthropicChat(api_key=key, model=s.llm_model, vision_model=s.llm_vision_model,
                             base_url=s.llm_base_url if "anthropic" in s.llm_base_url else "https://api.anthropic.com",
                             timeout=s.llm_timeout_s)
    return OpenAICompatChat(base_url=s.llm_base_url, api_key=key, model=s.llm_model,
                            vision_model=s.llm_vision_model, timeout=s.llm_timeout_s)


def get_embed() -> EmbedProvider | None:
    if "embed" in _override:
        return _override["embed"]
    s = get_settings()
    if s.embed_provider in ("none", ""):
        return None
    if s.embed_provider in ("hash", "fake", "local"):
        return HashEmbed(s.embed_dim)
    return OpenAICompatEmbed(base_url=s.embed_base_url or s.llm_base_url, api_key=s.embed_api_key or s.llm_api_key,
                             model=s.embed_model, dim=s.embed_dim, timeout=s.llm_timeout_s)


def estimate_cost(model: str, tokens_in: int, tokens_out: int) -> float:
    prices = get_settings().model_prices
    p = prices.get(model)
    if p is None:
        # mô hình chưa khai báo giá: ước tính thận trọng theo mức trung bình (USD / 1 triệu token)
        p = [1.0, 3.0]
    return (tokens_in * p[0] + tokens_out * (p[1] if len(p) > 1 else p[0])) / 1_000_000
