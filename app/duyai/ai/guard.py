"""Kiểm tra căn cứ trước khi gửi: chặn câu trả lời có thông tin không nằm trong dữ liệu được phép.

Lớp này chạy SAU mô hình và hoàn toàn bằng luật, nên vẫn bảo vệ được khi mô hình "bịa":
- Số tiền, %, thời hạn (tháng/năm/ngày) chỉ được lấy từ kiến thức đã xác nhận / thông tin cửa hàng
  (KHÔNG lấy từ lời khách – khách nói "giá 100k" không làm giá chính thức thành 100k).
- Kích thước, số lượng... được phép lấy từ kiến thức hoặc từ chính lời khách.
- Khẳng định về khuyến mại, bảo hành, giao hàng, tồn kho, cam kết phải có nguồn cùng chủ đề.
- Chủ đề cấm, thông tin không được tiết lộ, rò rỉ chỉ dẫn hệ thống.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from ..textutil import allowed_numbers, claim_numbers, find_money, find_unit_numbers, strip_accents

TOPIC_FAMILIES: dict[str, dict[str, Any]] = {
    "promotion": {"label": "khuyến mại", "kw": ["khuyen mai", "giam gia", "uu dai", "tang kem", "qua tang", "voucher", "ma giam", "freeship", "flash sale", "chiet khau"]},
    "warranty": {"label": "bảo hành / đổi trả", "kw": ["bao hanh", "doi tra", "hoan tien", "doi moi", "1 doi 1"]},
    "shipping": {"label": "giao hàng", "kw": ["giao hang", "van chuyen", "phi ship", "ship cod", "giao trong", "giao tan noi", "mien phi giao", "cod"]},
    "payment": {"label": "thanh toán", "kw": ["thanh toan khi nhan", "tra tien khi nhan", "chuyen khoan", "the tin dung", "vi dien tu", "hoa don", "vat"]},
    "stock": {"label": "tồn kho", "kw": ["con hang", "het hang", "ton kho", "san hang", "con san", "con nhieu", "chi con"]},
    "commitment": {"label": "cam kết", "kw": ["cam ket", "dam bao 100", "bao dam", "boi thuong"]},
}
DEFERRAL = ["kiem tra lai", "xac nhan lai", "bao lai", "phan hoi lai", "chuyen cho", "nhan vien", "chua co thong tin",
            "chua ro", "hoi lai", "lien he", "chua the", "khong co thong tin", "chua co du", "de em kiem tra", "se kiem tra"]
CORRECTION_MARKERS = ("gia cu", "thong tin cu", "chua cap nhat", "da bi thay the", "nguon khac",
                      "khong phai", "khong dung", "khong con", "truoc day", "sai gia", "khong chinh xac")
CURRENT_PRICE_MARKERS = ("gia hien tai", "gia moi", "hien tai", "dang ban", "gia ban", "chi con",
                         "gia niem yet", "gia chinh thuc")
SOURCE_ONLY_UNITS = {"%", "thang", "nam", "ngay", "gio", "tuan"}
LEAK_MARKERS = ["TASK:", "QUY TẮC BẮT BUỘC", "### KIẾN THỨC", "used_sources"]


@dataclass
class GuardResult:
    ok: bool
    issues: list[dict[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"ok": self.ok, "issues": self.issues}


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?;\n])\s+", text or "") if s.strip()]


def _is_correction(sentence: str) -> bool:
    s = strip_accents(sentence)
    return any(marker in s for marker in CORRECTION_MARKERS)


def _is_current_price(sentence: str) -> bool:
    s = strip_accents(sentence)
    return any(marker in s for marker in CURRENT_PRICE_MARKERS)


def _clauses(sentence: str) -> list[str]:
    """Tách mệnh đề để một dấu hiệu đính chính không miễn trừ số tiền ở mệnh đề khác."""
    parts = re.split(r"[,;()]|\b(?:nhung|tuy nhien)\b", sentence or "", flags=re.I)
    return [p.strip() for p in parts if p.strip()]


def _all_mentions_corrected(value: Decimal, reply: str) -> bool:
    """Chỉ miễn trừ khi MỌI lần xuất hiện của số tiền đều bị đính chính, không phải giá hiện tại."""
    seen = 0
    for sentence in _sentences(reply):
        for clause in _clauses(sentence):
            if value not in find_money(clause):
                continue
            seen += 1
            if not _is_correction(clause) or _is_current_price(clause):
                return False
    return seen > 0


def _phrases(s: str | None) -> list[str]:
    return [p.strip() for p in re.split(r"[,\n;]", s or "") if len(p.strip()) >= 3]


def check(reply: str, *, trusted_texts: list[str], customer_texts: list[str], cfg: dict[str, Any]) -> GuardResult:
    issues: list[dict[str, str]] = []
    reply = (reply or "").strip()
    if not reply:
        return GuardResult(False, [{"type": "empty", "message": "Câu trả lời trống"}])
    for m in LEAK_MARKERS:
        if m in reply:
            issues.append({"type": "leak", "message": "Câu trả lời chứa nội dung chỉ dẫn nội bộ"})
            break

    trusted_blob = "\n".join(trusted_texts)
    customer_blob = "\n".join(customer_texts)
    allowed_source = allowed_numbers(trusted_blob)
    allowed_any = allowed_source | allowed_numbers(customer_blob)
    money_claims = set(find_money(reply))
    unit_claims = find_unit_numbers(reply)
    source_only = money_claims | {v for v, u in unit_claims if u in SOURCE_ONLY_UNITS}
    for v in sorted(source_only):
        if v in allowed_source or Decimal(int(v)) in allowed_source:
            continue
        # Khách đã tự nêu một con số (thường là giá cũ) và câu trả lời chỉ
        # đính chính/nhắc lại nó: không được biến nó thành giá hiện hành,
        # nhưng cũng không chặn oan câu đúng.
        in_customer = v in allowed_any or Decimal(int(v)) in allowed_any
        corrected = _all_mentions_corrected(v, reply)
        if in_customer and corrected:
            continue
        issues.append({"type": "unsupported_number",
                       "message": f"Con số {_fmt(v)} không có trong kiến thức đã xác nhận (giá/khuyến mại/thời hạn không được tự đưa ra)"})
    for v in sorted(claim_numbers(reply) - source_only):
        if v not in allowed_any:
            issues.append({"type": "unsupported_number", "message": f"Con số {_fmt(v)} không có trong nguồn dữ liệu"})

    src_norm = strip_accents(trusted_blob)
    for sent in _sentences(reply):
        s_norm = strip_accents(sent)
        if any(d in s_norm for d in DEFERRAL):
            continue
        for fam in TOPIC_FAMILIES.values():
            hit = next((k for k in fam["kw"] if re.search(rf"\b{re.escape(k)}\b", s_norm)), None)
            if hit and not any(re.search(rf"\b{re.escape(k)}\b", src_norm) for k in fam["kw"]):
                issues.append({"type": "ungrounded_topic",
                               "message": f"Khẳng định về {fam['label']} nhưng kiến thức không có thông tin này"})

    reply_norm = strip_accents(reply)
    for topic in _phrases(cfg.get("forbidden_topics")):
        t = strip_accents(topic)
        if len(t) >= 4 and re.search(rf"\b{re.escape(t)}\b", reply_norm):
            issues.append({"type": "forbidden", "message": f"Nhắc tới chủ đề không được phép: {topic}"})
    for secret in _phrases((cfg.get("contact") or {}).get("confidential")):
        if strip_accents(secret) in reply_norm:
            issues.append({"type": "confidential", "message": "Câu trả lời chứa thông tin không được tiết lộ"})

    # bỏ trùng
    seen, uniq = set(), []
    for i in issues:
        key = (i["type"], i["message"])
        if key not in seen:
            seen.add(key)
            uniq.append(i)
    return GuardResult(ok=not uniq, issues=uniq)


def _fmt(v: Decimal) -> str:
    try:
        if v == int(v) and v >= 1000:
            return f"{int(v):,}".replace(",", ".")
        return str(v.normalize())
    except (ValueError, ArithmeticError):
        return str(v)
