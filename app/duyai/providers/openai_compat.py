"""Nhà cung cấp tương thích OpenAI API: OpenAI, Google Gemini (endpoint OpenAI), OpenRouter, Ollama, DeepSeek, vLLM..."""
from __future__ import annotations

import base64
from typing import Any

import httpx

from .base import ImageInput, LLMResult, ProviderError


class OpenAICompatChat:
    name = "openai_compat"

    def __init__(self, base_url: str, api_key: str, model: str, vision_model: str = "", timeout: int = 60,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.vision_model = vision_model or model
        self.supports_vision = True
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def chat(self, messages: list[dict[str, Any]], *, json_mode: bool = False, max_tokens: int = 800,
             temperature: float = 0.2, images: list[ImageInput] | None = None, model: str | None = None) -> LLMResult:
        msgs = [dict(m) for m in messages]
        use_model = model or (self.vision_model if images else self.model)
        if images:
            last = msgs[-1]
            parts: list[dict[str, Any]] = [{"type": "text", "text": last["content"]}]
            for img in images:
                b64 = base64.b64encode(img.data).decode()
                parts.append({"type": "image_url", "image_url": {"url": f"data:{img.mime};base64,{b64}"}})
            last["content"] = parts
        body: dict[str, Any] = {"model": use_model, "messages": msgs, "max_tokens": max_tokens, "temperature": temperature}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        data = self._post(body)
        if data is None and json_mode:  # một số máy chủ không hỗ trợ response_format
            body.pop("response_format", None)
            data = self._post(body)
        if data is None:
            raise ProviderError("Không gọi được mô hình")
        try:
            text = data["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as e:
            raise ProviderError(f"Phản hồi mô hình không đúng định dạng: {e}") from e
        usage = data.get("usage") or {}
        return LLMResult(text=text, tokens_in=int(usage.get("prompt_tokens") or 0),
                         tokens_out=int(usage.get("completion_tokens") or 0), model=use_model, raw=data)

    def _post(self, body: dict[str, Any]) -> dict[str, Any] | None:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        try:
            r = self._client.post(f"{self.base_url}/chat/completions", json=body, headers=headers)
        except httpx.HTTPError as e:
            raise ProviderError(f"Lỗi kết nối tới mô hình: {e}") from e
        if r.status_code == 400 and "response_format" in body:
            return None
        if r.status_code >= 400:
            raise ProviderError(f"Mô hình trả lỗi {r.status_code}: {r.text[:300]}")
        return r.json()


class OpenAICompatEmbed:
    name = "openai_compat"

    def __init__(self, base_url: str, api_key: str, model: str, dim: int, timeout: int = 60,
                 transport: httpx.BaseTransport | None = None):
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.model = model
        self.dim = dim
        self._client = httpx.Client(timeout=timeout, transport=transport)

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        if not texts:
            return [], 0
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body: dict[str, Any] = {"model": self.model, "input": texts}
        if self.dim:
            body["dimensions"] = self.dim
        try:
            r = self._client.post(f"{self.base_url}/embeddings", json=body, headers=headers)
            if r.status_code == 400 and "dimensions" in body:  # mô hình không hỗ trợ tham số dimensions
                body.pop("dimensions")
                r = self._client.post(f"{self.base_url}/embeddings", json=body, headers=headers)
        except httpx.HTTPError as e:
            raise ProviderError(f"Lỗi kết nối dịch vụ embedding: {e}") from e
        if r.status_code >= 400:
            raise ProviderError(f"Dịch vụ embedding trả lỗi {r.status_code}: {r.text[:300]}")
        data = r.json()
        vecs = [d["embedding"] for d in sorted(data["data"], key=lambda d: d.get("index", 0))]
        if vecs and len(vecs[0]) != self.dim:
            raise ProviderError(f"Embedding có {len(vecs[0])} chiều, cấu hình EMBED_DIM={self.dim}. Hãy sửa EMBED_DIM.")
        return vecs, int((data.get("usage") or {}).get("prompt_tokens") or 0)
