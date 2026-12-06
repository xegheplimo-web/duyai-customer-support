"""Tiện ích xử lý tiếng Việt: bỏ dấu, chuẩn hóa tên, đọc số tiền và số có đơn vị."""
from __future__ import annotations

import re
import unicodedata
from decimal import Decimal, InvalidOperation


def strip_accents(s: str) -> str:
    s = (s or "").replace("đ", "d").replace("Đ", "D")
    s = unicodedata.normalize("NFD", s)
    s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    return unicodedata.normalize("NFC", s).lower()


def normalize_name(s: str) -> str:
    s = strip_accents(s)
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def tokens(s: str) -> list[str]:
    return [t for t in normalize_name(s).split() if t]


# ----------------------------------------------------------------------------- tiền
_MONEY_RE = re.compile(
    r"""(?<![\w.,])
    (?P<num>\d{1,3}(?:[.,\s]\d{3})+|\d+(?:[.,]\d+)?)      # 450.000 | 450,000 | 450 | 1,5
    \s*
    (?P<unit>tri[eệ]u|tr(?:\d)?|ngh[iì]n|ng[aà]n|k|vn[dđ]|đồng|dong|đ|d|usd|\$)?
    (?P<tail>\d)?                                           # 2tr5
    (?![\w])""",
    re.IGNORECASE | re.VERBOSE,
)


def _to_decimal(num: str) -> Decimal | None:
    raw = num.strip().replace(" ", "")
    if re.fullmatch(r"\d{1,3}([.,]\d{3})+", raw):
        raw = re.sub(r"[.,]", "", raw)
    else:
        raw = raw.replace(",", ".")
    try:
        return Decimal(raw)
    except InvalidOperation:
        return None


def parse_money_match(m: re.Match) -> Decimal | None:
    val = _to_decimal(m.group("num"))
    if val is None:
        return None
    unit = strip_accents(m.group("unit") or "")
    tail = m.group("tail")
    if unit.startswith("trieu") or unit.startswith("tr"):
        val = val * 1_000_000
        extra = unit[2:] if unit.startswith("tr") and len(unit) == 3 else (tail or "")
        if extra and extra.isdigit():
            val += Decimal(extra) * 100_000  # 2tr5 = 2.500.000
    elif unit in ("k", "nghin", "ngan"):
        val = val * 1000
    return val


def find_money(text: str) -> list[Decimal]:
    """Tìm các số tiền rõ ràng (có đơn vị tiền tệ hoặc có dấu phân cách hàng nghìn ≥ 1.000)."""
    out: list[Decimal] = []
    for m in _MONEY_RE.finditer(text or ""):
        unit = m.group("unit")
        num = m.group("num")
        has_sep = bool(re.fullmatch(r"\d{1,3}([.,\s]\d{3})+", num.strip()))
        if not unit and not has_sep:
            continue
        if unit and strip_accents(unit) == "d" and not has_sep and len(num) < 4:
            # "3d" trong "3D" hoặc "4d" (ngày) – không coi là tiền
            continue
        v = parse_money_match(m)
        if v is not None and v >= 1000:
            out.append(v)
    return out


# ----------------------------------------------------------------------------- số có đơn vị / phần trăm / thời hạn
_UNIT_WORDS = r"%|cm|mm|m|km|kg|g|gram|l[ií]t|ml|inch|in|tháng|thang|năm|nam|ngày|ngay|giờ|gio|tuần|tuan|cái|chiếc|bộ|sp"
_UNIT_RE = re.compile(
    r"(?<![\d.,])(?P<expr>\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)*)\s*(?P<unit>" + _UNIT_WORDS + r")(?![a-zA-Zà-ỹÀ-Ỹ])",
    re.IGNORECASE,
)
_PLAIN_NUM_RE = re.compile(r"(?<![\d.,])(?:\d{1,3}(?:[.,]\d{3})+|\d+(?:[.,]\d+)?)(?![\d])")


def find_unit_numbers(text: str) -> list[tuple[Decimal, str]]:
    out = []
    for m in _UNIT_RE.finditer(text or ""):
        unit = strip_accents(m.group("unit"))
        for part in re.split(r"\s*[x×]\s*", m.group("expr")):
            v = _to_decimal(part)
            if v is not None:
                out.append((v, unit))
    return out


def _raw_numbers(text: str) -> set[Decimal]:
    found: set[Decimal] = set()
    for m in _PLAIN_NUM_RE.finditer(text or ""):
        v = _to_decimal(m.group(0))
        if v is not None:
            found.add(v)
    for m in re.finditer(r"(\d+)m(\d)\b", text or ""):  # 1m5 = 1.5m
        found.add(Decimal(f"{m.group(1)}.{m.group(2)}"))
    return found


def allowed_numbers(text: str) -> set[Decimal]:
    """Mọi con số có trong nguồn (đọc theo nhiều cách) – tập "được phép" khi kiểm tra căn cứ."""
    found = _raw_numbers(text)
    found.update(find_money(text))
    found.update(v for v, _ in find_unit_numbers(text))
    return found


def claim_numbers(text: str) -> set[Decimal]:
    """Các con số mang tính khẳng định trong câu trả lời: số tiền, số có đơn vị, số > 10."""
    text = text or ""
    claims: set[Decimal] = set(find_money(text))
    claims.update(v for v, _ in find_unit_numbers(text))
    stripped = _MONEY_RE.sub(lambda m: " " if (m.group("unit") or re.fullmatch(r"\d{1,3}([.,\s]\d{3})+", m.group("num").strip())) else m.group(0), text)
    stripped = _UNIT_RE.sub(" ", stripped)
    claims.update(v for v in _raw_numbers(stripped) if v > 10)
    return claims


def all_numbers(text: str) -> set[Decimal]:
    return allowed_numbers(text)


def format_vnd(v: Decimal | float | int | None) -> str:
    if v is None:
        return "chưa có giá"
    n = int(Decimal(str(v)))
    return f"{n:,}".replace(",", ".") + "đ"
