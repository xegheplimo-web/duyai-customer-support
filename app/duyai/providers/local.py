"""Nhà cung cấp chạy cục bộ, không cần Internet:

- HashEmbed: embedding băm từ khóa (chất lượng thấp hơn mô hình thật, đủ cho tìm kiếm cơ bản/kiểm thử).
- FakeChat: mô hình "giả lập" có hành vi xác định, dùng cho kiểm thử tự động và chế độ demo khi chưa có khóa API.
  FakeChat KHÔNG dùng cho khách hàng thật.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any

from ..knowledge.heuristics import extract_products_from_text
from ..textutil import find_money, format_vnd, normalize_name, tokens
from .base import ImageInput, LLMResult


class HashEmbed:
    name = "hash"

    def __init__(self, dim: int):
        self.dim = dim

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        toks = tokens(text)
        feats = toks + [a + "_" + b for a, b in zip(toks, toks[1:])]
        for f in feats:
            h = int(hashlib.md5(f.encode()).hexdigest(), 16)
            v[h % self.dim] += 1.0 if (h >> 8) % 2 else -1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        return [self._vec(t) for t in texts], sum(len(t) // 4 for t in texts)


PRICE_Q = re.compile(r"\b(gia|bao nhieu|nhieu tien|bn|bao tien|het bao nhieu)\b")


class FakeChat:
    name = "fake"
    supports_vision = False

    def __init__(self) -> None:
        self.hallucinate = False      # bật để mô phỏng mô hình "bịa" – dùng kiểm tra lớp chặn
        self.calls: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], *, json_mode: bool = False, max_tokens: int = 800,
             temperature: float = 0.2, images: list[ImageInput] | None = None, model: str | None = None) -> LLMResult:
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        user = messages[-1]["content"] if messages else ""
        task = (re.search(r"TASK:\s*(\w+)", system) or re.search(r"TASK:\s*(\w+)", user))
        task_name = task.group(1) if task else "chat"
        self.calls.append({"task": task_name, "user": user})
        handler = getattr(self, f"_task_{task_name}", self._task_chat)
        out = handler(user)
        text = json.dumps(out, ensure_ascii=False) if isinstance(out, dict) else str(out)
        return LLMResult(text=text, tokens_in=len(system + user) // 4, tokens_out=len(text) // 4, model="fake")

    # ---- trả lời khách
    def _task_reply(self, user: str) -> dict[str, Any]:
        facts = re.findall(r"^\[(S\d+)\]\s*(.+)$", _section(user, "KIẾN THỨC"), re.M)
        question = _section(user, "TIN NHẮN CẦN TRẢ LỜI").strip()
        q_norm = normalize_name(question)
        q_toks = set(q_norm.split())
        best, best_score = None, 0
        for sid, fact in facts:
            f_toks = set(normalize_name(fact.split("|")[0]).split())
            score = len(q_toks & f_toks) - 0.1 * len(f_toks - q_toks)
            if score > best_score:
                best, best_score = (sid, fact), score
        asks_price = bool(PRICE_Q.search(q_norm))
        if best and "CHƯA XÁC NHẬN" in best[1]:
            return {"reply": "Dạ giá sản phẩm này em cần kiểm tra lại cho chính xác, em phản hồi anh/chị ngay ạ.", "used_sources": [best[0]],
                    "needs_human": True, "reason": "giá chưa xác nhận", "confidence": 0.4}
        if best and best_score >= 2:
            sid, fact = best
            m = re.search(r"Giá:\s*([^|]+)", fact)
            name = fact.split("|")[0].strip()
            if asks_price and m and "chưa có giá" not in m.group(1):
                return {"reply": f"Dạ {name} có giá {m.group(1).strip()} ạ.", "used_sources": [sid],
                        "needs_human": False, "reason": "", "confidence": 0.9}
            if not asks_price:
                return {"reply": f"Dạ bên em có {name} ạ. Anh/chị cần em tư vấn thêm gì không ạ?", "used_sources": [sid],
                        "needs_human": False, "reason": "", "confidence": 0.7}
        if self.hallucinate:
            return {"reply": "Dạ sản phẩm này giá 999.000đ, đang giảm 20% và bảo hành 24 tháng ạ.", "used_sources": [],
                    "needs_human": False, "reason": "", "confidence": 0.95}
        return {"reply": "Dạ em chưa có đủ thông tin để trả lời chính xác, em xin phép kiểm tra lại và phản hồi anh/chị ngay ạ.",
                "used_sources": [], "needs_human": True, "reason": "thiếu dữ liệu", "confidence": 0.3}

    def _task_extract_products(self, user: str) -> dict[str, Any]:
        text = _section(user, "NỘI DUNG") or user
        return {"products": extract_products_from_text(text), "summary": "Trích xuất bằng luật (chế độ demo)"}

    def _task_memory(self, user: str) -> dict[str, Any]:
        convo = _section(user, "HỘI THOẠI")
        items = []
        for line in convo.splitlines():
            if not line.startswith("Khách:"):
                continue
            t = line[6:].strip()
            if re.search(r"\b(cần|muốn|tìm)\b", t, re.I):
                items.append({"kind": "need", "content": t})
            if re.search(r"\b(thích|ưng)\b", t, re.I):
                items.append({"kind": "preference", "content": t})
        return {"memories": items[:5]}

    def _task_config_from_text(self, user: str) -> dict[str, Any]:
        t = normalize_name(user)
        cfg: dict[str, Any] = {}
        if "ban hang" in t or "tu van" in t:
            cfg.update({"role": "Nhân viên tư vấn bán hàng", "goal": "Tư vấn đúng nhu cầu và chốt đơn"})
        if "than thien" in t or "vui ve" in t:
            cfg["style"] = "Thân thiện, vui vẻ"
        if "ngan gon" in t:
            cfg["reply_length"] = "short"
        m = re.search(r"ten (?:la )?(\w+)", t)
        if m:
            cfg["assistant_name"] = m.group(1).capitalize()
        return {"config": cfg}

    def _task_describe_image(self, user: str) -> dict[str, Any]:
        return {"description": "Khách gửi một hình ảnh (chế độ demo không đọc được nội dung ảnh)."}

    def _task_chat(self, user: str) -> str:
        return "OK"


def _section(text: str, title: str) -> str:
    m = re.search(rf"### {re.escape(title)}\s*\n(.*?)(?=\n### |\Z)", text, re.S)
    return m.group(1) if m else ""


def demo_price_line(name: str, price: float | None) -> str:
    return f"{name} | Giá: {format_vnd(price)}"


__all__ = ["HashEmbed", "FakeChat", "find_money"]
