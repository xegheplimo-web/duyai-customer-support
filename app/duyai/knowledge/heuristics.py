"""Trích xuất sản phẩm bằng luật (không cần mô hình): dùng cho bảng tính, OCR dự phòng và chế độ demo/kiểm thử.

Khi có mô hình AI, hệ thống ưu tiên mô hình để hiểu ngữ cảnh; các luật dưới đây là lớp dự phòng
và lớp kiểm tra chéo (ví dụ: giá do mô hình đọc phải khớp với số tiền có trong văn bản gốc).
"""
from __future__ import annotations

import re
from decimal import Decimal
from typing import Any

from ..textutil import _MONEY_RE, find_money, normalize_name, strip_accents

SIZE_RE = re.compile(
    r"(\d+(?:[.,]\d+)?\s*m\s*\d*\s*[x×]\s*\d+(?:[.,]\d+)?\s*m\s*\d*|\d+(?:[.,]\d+)?\s*[x×]\s*\d+(?:[.,]\d+)?(?:\s*[x×]\s*\d+(?:[.,]\d+)?)?\s*(?:cm|mm|m)\b|\d+m\d\b)",
    re.IGNORECASE,
)
MATERIAL_WORDS = ["pvc", "cotton", "vải nhung", "nhung", "cao su", "gỗ", "nhựa", "inox", "da", "lụa", "polyester", "tpu", "vinyl"]
CATEGORY_RULES = [
    (("dem", "nem"), "Đệm / Nệm"),
    (("bom",), "Bơm / Phụ kiện"),
    (("ghe", "sofa"), "Ghế / Sofa"),
    (("goi",), "Gối"),
    (("be boi", "ho boi", "phao"), "Bể bơi / Phao"),
    (("chan", "ga", "drap"), "Chăn ga"),
]
HEADER_MAP = {
    "name": ["ten san pham", "san pham", "ten hang", "ten", "mat hang", "product", "name", "model", "ma hang"],
    "price": ["gia ban", "gia le", "don gia", "gia", "price", "thanh tien"],
    "variant": ["kich thuoc", "kich co", "size", "quy cach", "phien ban", "variant"],
    "brand": ["thuong hieu", "hang", "brand", "nhan hieu"],
    "category": ["danh muc", "loai", "nhom", "category"],
    "material": ["chat lieu", "material"],
    "description": ["mo ta", "dac diem", "cong dung", "ghi chu", "description", "note"],
    "unit": ["don vi", "dvt", "unit"],
}


_POLICY_RE = re.compile(r"\b(phi (giao|ship|van chuyen)|mien phi|don (hang )?tu|giam gia|khuyen mai|bao hanh|doi tra|chinh sach|dat coc|phu thu)\b")


def guess_category(name: str) -> str | None:
    n = normalize_name(name)
    for keys, cat in CATEGORY_RULES:
        if any(re.search(rf"\b{k}\b", n) for k in keys):
            return cat
    return None


def guess_brand(text: str) -> str | None:
    words = re.findall(r"\b[A-Z][A-Za-z0-9\-]{2,}\b", text)
    for w in words:
        if strip_accents(w) == w.lower() and not w.isdigit():  # chữ Latin không dấu, viết hoa
            return w
    return None


def guess_material(text: str) -> str | None:
    t = strip_accents(text)
    for w in MATERIAL_WORDS:
        if re.search(rf"\b{strip_accents(w)}\b", t):
            return w.upper() if w in ("pvc", "tpu") else w
    return None


def extract_products_from_text(text: str, source_ref_prefix: str = "") -> list[dict[str, Any]]:
    """Đọc từng dòng; dòng nào có tên + giá thì coi là một sản phẩm."""
    products: list[dict[str, Any]] = []
    for idx, raw in enumerate((text or "").splitlines(), start=1):
        line = raw.strip(" \t|•-*·")
        if len(line) < 4 or not re.search(r"[A-Za-zÀ-ỹ]{2,}", line):
            continue
        amounts = find_money(line)
        if len(amounts) >= 2 or _POLICY_RE.search(strip_accents(line)):
            continue  # câu chính sách (phí giao hàng, miễn phí cho đơn từ...) – không phải sản phẩm
        if not amounts:
            m = re.search(r"(?<![\d.,])(\d{4,9})(?![\d.,])\s*$", line)  # giá trơn cuối dòng: "... 450000"
            if m and not SIZE_RE.search(line[m.start() - 3: m.end()]):
                amounts = [Decimal(m.group(1))]
        if not amounts:
            continue
        price = amounts[-1] if len(amounts) == 1 else min(amounts)
        name = _MONEY_RE.sub(lambda mm: " " if mm.group("unit") or re.fullmatch(r"\d{1,3}([.,\s]\d{3})+", mm.group("num").strip()) else mm.group(0), line)
        name = re.sub(r"(?<![\d.,])\d{4,9}\s*$", " ", name)
        name = re.sub(r"\b(gi[aá](?:\s*b[aá]n)?|price|ch[iỉ]|c[oò]n)\b\s*[:=]?", " ", name, flags=re.I)
        size = SIZE_RE.search(name)
        variant = re.sub(r"\s+", " ", size.group(1)).strip() if size else None
        name = re.sub(r"[|:;=\t]+", " ", name)
        name = re.sub(r"\s*[-–—]\s*$", "", re.sub(r"\s+", " ", name)).strip(" -–—,.")
        if len(normalize_name(name)) < 3:
            continue
        products.append({
            "name": name,
            "brand": guess_brand(name),
            "category": guess_category(name),
            "variant": variant,
            "price": float(price),
            "price_text": line,
            "currency": "VND",
            "material": guess_material(line),
            "attributes": {},
            "description": None,
            "source_ref": f"{source_ref_prefix}dòng {idx}".strip(),
            "confidence": 0.55 if len(amounts) == 1 else 0.35,
        })
    return products


def map_headers(headers: list[str]) -> dict[str, int]:
    mapping: dict[str, int] = {}
    normed = [normalize_name(h or "") for h in headers]
    for field, keys in HEADER_MAP.items():
        for k in keys:
            for i, h in enumerate(normed):
                if i in mapping.values():
                    continue
                if h == k or (k in h and len(k) >= 3):
                    mapping.setdefault(field, i)
            if field in mapping:
                break
    return mapping


def products_from_table(headers: list[str], rows: list[list[Any]], sheet: str = "") -> list[dict[str, Any]]:
    mp = map_headers(headers)
    if "name" not in mp:
        return []
    out: list[dict[str, Any]] = []
    for r_idx, r in enumerate(rows, start=2):
        def cell(f: str) -> Any:
            i = mp.get(f)
            return r[i] if i is not None and i < len(r) else None
        name = str(cell("name") or "").strip()
        if not name:
            continue
        price_raw = cell("price")
        price: float | None = None
        if isinstance(price_raw, (int, float)) and price_raw > 0:
            price = float(price_raw)
        elif price_raw:
            amounts = find_money(str(price_raw)) or ([Decimal(re.sub(r"\D", "", str(price_raw)))] if re.sub(r"\D", "", str(price_raw)) else [])
            price = float(amounts[0]) if amounts else None
        extra = {headers[i]: r[i] for i in range(min(len(headers), len(r)))
                 if i not in mp.values() and r[i] not in (None, "") and headers[i]}
        out.append({
            "name": name,
            "brand": (str(cell("brand")).strip() if cell("brand") else None) or guess_brand(name),
            "category": (str(cell("category")).strip() if cell("category") else None) or guess_category(name),
            "variant": str(cell("variant")).strip() if cell("variant") else None,
            "price": price,
            "price_text": str(price_raw) if price_raw is not None else None,
            "currency": "VND",
            "unit": str(cell("unit")).strip() if cell("unit") else None,
            "material": str(cell("material")).strip() if cell("material") else guess_material(name),
            "attributes": {str(k): str(v) for k, v in extra.items()},
            "description": str(cell("description")).strip() if cell("description") else None,
            "source_ref": f"{sheet + ' ' if sheet else ''}dòng {r_idx}".strip(),
            "confidence": 0.9 if price is not None else 0.7,
        })
    return out
