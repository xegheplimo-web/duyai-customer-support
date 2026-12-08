"""Answer-quality probe trên ngữ cảnh retrieval thật.

Module này chỉ dựng prompt/chấm điểm; việc gọi provider thật nằm trong test
gated để không vô tình gửi dữ liệu ra ngoài khi chạy test thường.
"""
from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
from audit_external_corpus import redact_pii

ABSTENTION_TERMS = (
    "khong tim thay",
    "khong co thong tin",
    "khong de cap",
    "khong xac dinh",
    "khong du du lieu",
    "khong the tra loi",
    "khong co du lieu",
)


def fold(value: str) -> str:
    value = unicodedata.normalize("NFD", str(value)).lower()
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"[^a-z0-9%]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def build_context(results: list[dict[str, Any]], max_chars: int = 6_000) -> str:
    parts: list[str] = []
    used = 0
    for item in results:
        title = str(item.get("document_title") or item.get("title") or "").strip()
        text = str(item.get("text") or "").strip()
        block = f"Nguồn: {title}\n{text}".strip() if title else text
        if not block:
            continue
        if used + len(block) > max_chars:
            block = block[: max(0, max_chars - used)]
        if block:
            parts.append(block)
            used += len(block)
        if used >= max_chars:
            break
    return "\n\n---\n\n".join(parts)


def build_messages(question: str, contexts: list[str]) -> list[dict[str, str]]:
    context = "\n\n---\n\n".join(contexts)
    system = (
        "Bạn là trợ lý chăm sóc khách hàng. CHỈ dùng NGỮ CẢNH được cung cấp. "
        "Không bịa, không dùng kiến thức bên ngoài. Nếu ngữ cảnh không có câu trả lời, "
        "nói rõ là không tìm thấy thông tin. Trả lời ngắn gọn bằng tiếng Việt."
    )
    user = f"NGỮ CẢNH:\n{context}\n\nCÂU HỎI: {question}\n\nTRẢ LỜI:"
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def score_answer(answer: str, case: dict[str, Any]) -> bool:
    answer_folded = fold(answer)
    if not case.get("answerable", True):
        return any(term in answer_folded for term in ABSTENTION_TERMS)

    expected = [fold(x) for x in (case.get("expect_any") or []) if str(x).strip()]
    if expected:
        return any(token in answer_folded for token in expected)

    reference = fold(case.get("reference_answer") or "")
    if not reference:
        return False
    if reference in answer_folded:
        return True
    tokens = [t for t in reference.split() if len(t) > 1]
    if not tokens:
        return False
    hits = sum(1 for token in tokens if token in answer_folded)
    return hits / len(tokens) >= 0.8


def redact_for_provider(*parts: str) -> list[str]:
    return [redact_pii(part) for part in parts]
