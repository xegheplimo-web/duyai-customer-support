"""Nhà cung cấp Anthropic (Claude) – gọi trực tiếp Messages API."""
from __future__ import annotations

import base64
from typing import Any

import httpx

from .base import ImageInput, LLMResult, ProviderError


class AnthropicChat:
    name = "anthropic"
    supports_vision = True

    def __init__(self, api_key: str, model: str, vision_model: str = "", base_url: str = "https://api.anthropic.com",
                 timeout: int = 60, transport: httpx.BaseTransport | None = None):
        self.base_url = (base_url or "https://api.anthropic.com").rstrip("/")
        if self.base_url.endswith("/v1"):
            self.base_url = self.base_url[:-3]
        self.api_key = api_key
        self.model = model
        self.vision_model = vision_model or model
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def chat(self, messages: list[dict[str, Any]], *, json_mode: bool = False, max_tokens: int = 800,
             temperature: float = 0.2, images: list[ImageInput] | None = None, model: str | None = None) -> LLMResult:
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        if json_mode:
            system += "\n\nChỉ trả về một đối tượng JSON hợp lệ, không thêm chữ nào khác."
        conv: list[dict[str, Any]] = []
        for m in messages:
            if m["role"] == "system":
                continue
            conv.append({"role": m["role"], "content": m["content"]})
        if images and conv:
            parts: list[dict[str, Any]] = []
            for img in images:
                parts.append({"type": "image", "source": {"type": "base64", "media_type": img.mime,
                                                          "data": base64.b64encode(img.data).decode()}})
            parts.append({"type": "text", "text": conv[-1]["content"]})
            conv[-1]["content"] = parts
        use_model = model or (self.vision_model if images else self.model)
        body = {"model": use_model, "max_tokens": max_tokens, "temperature": temperature, "system": system, "messages": conv}
        headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01", "content-type": "application/json"}
        try:
            r = self._client.post(f"{self.base_url}/v1/messages", json=body, headers=headers)
        except httpx.HTTPError as e:
            raise ProviderError(f"Lỗi kết nối tới Anthropic: {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"Anthropic trả lỗi {r.status_code}: {r.text[:300]}")
        data = r.json()
        text = "".join(p.get("text", "") for p in data.get("content", []) if p.get("type") == "text")
        usage = data.get("usage") or {}
        return LLMResult(text=text, tokens_in=int(usage.get("input_tokens") or 0),
                         tokens_out=int(usage.get("output_tokens") or 0), model=use_model, raw=data)
