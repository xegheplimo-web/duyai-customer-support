"""Lớp Model Provider: giao diện chung để thay đổi mô hình AI mà không sửa phần còn lại của hệ thống."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Protocol


class ProviderError(RuntimeError):
    """Lỗi khi gọi mô hình (mạng, khóa API, hết hạn mức...)."""


@dataclass
class LLMResult:
    text: str
    tokens_in: int = 0
    tokens_out: int = 0
    model: str = ""
    raw: dict[str, Any] = field(default_factory=dict)

    def json(self) -> dict[str, Any]:
        return parse_json_loose(self.text)


@dataclass
class ImageInput:
    data: bytes
    mime: str = "image/png"


class ChatProvider(Protocol):
    name: str
    supports_vision: bool

    def chat(self, messages: list[dict[str, Any]], *, json_mode: bool = False, max_tokens: int = 800,
             temperature: float = 0.2, images: list[ImageInput] | None = None, model: str | None = None) -> LLMResult: ...


class EmbedProvider(Protocol):
    name: str
    dim: int

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int]: ...


def parse_json_loose(text: str) -> dict[str, Any]:
    """Đọc JSON từ câu trả lời của mô hình, kể cả khi bị bọc trong ```json ... ```."""
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*(.*?)```", t, re.S)
    if m:
        t = m.group(1).strip()
    try:
        v = json.loads(t)
        return v if isinstance(v, dict) else {"items": v}
    except json.JSONDecodeError:
        pass
    start, end = t.find("{"), t.rfind("}")
    if start != -1 and end > start:
        try:
            v = json.loads(t[start:end + 1])
            return v if isinstance(v, dict) else {"items": v}
        except json.JSONDecodeError:
            pass
    raise ProviderError("Mô hình không trả về JSON hợp lệ")
