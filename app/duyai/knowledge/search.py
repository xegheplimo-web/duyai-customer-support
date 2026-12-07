"""Tìm kiếm kiến thức lai: từ khóa (không dấu, gần đúng) + ngữ nghĩa (vector) – gộp bằng Reciprocal Rank Fusion.

Chỉ trả về dữ liệu còn hiệu lực: tài liệu đang bật, đã xử lý xong, sản phẩm không bị thay thế/tắt.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..ai import llm
from ..db import rows, tenant_conn, vec_literal
from ..providers.base import ProviderError
import re
from decimal import Decimal

from ..textutil import _MONEY_RE, format_vnd, normalize_name, parse_money_match


@dataclass
class Source:
    sid: str
    kind: str                       # product | chunk | business
    text: str
    document_id: int | None = None
    document_title: str = ""
    source_ref: str = ""
    product_id: int | None = None
    status: str = "active"
    trusted_price: bool = True
    score: float = 0.0
    extra: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"sid": self.sid, "kind": self.kind, "text": self.text, "document_id": self.document_id,
                "document_title": self.document_title, "source_ref": self.source_ref, "product_id": self.product_id,
                "status": self.status, "trusted_price": self.trusted_price}


def product_line(p: dict[str, Any]) -> tuple[str, bool]:
    trusted = p["status"] == "active" and not any(i.get("type") in ("price_unverified", "conflict") for i in (p.get("issues") or []))
    parts = [p["name"]]
    if p.get("brand") and p["brand"].lower() not in p["name"].lower():
        parts.append(f"Thương hiệu: {p['brand']}")
    if p.get("variant"):
        parts.append(f"Kích thước/phiên bản: {p['variant']}")
    if p.get("price") is not None and trusted:
        parts.append(f"Giá: {format_vnd(p['price'])}" + (f"/{p['unit']}" if p.get("unit") else ""))
    elif p.get("price") is not None:
        parts.append("Giá: CHƯA XÁC NHẬN – không được báo giá, hãy hẹn kiểm tra lại")
    else:
        parts.append("Giá: chưa có giá")
    if p.get("material"):
        parts.append(f"Chất liệu: {p['material']}")
    if p.get("category"):
        parts.append(f"Danh mục: {p['category']}")
    for k, v in list((p.get("attributes") or {}).items())[:8]:
        parts.append(f"{k}: {v}")
    if p.get("description"):
        parts.append(f"Mô tả: {p['description'][:300]}")
    return " | ".join(parts), trusted


def _scope_clause(scope: dict[str, Any] | None, alias: str) -> tuple[str, dict[str, Any]]:
    if scope and scope.get("mode") == "selected":
        ids = [int(x) for x in scope.get("document_ids") or []]
        return f" AND {alias}.id = ANY(:scope_ids)", {"scope_ids": ids or [-1]}
    return "", {}


def search(tenant: dict[str, Any], query: str, *, k: int = 8, scope: dict[str, Any] | None = None) -> list[Source]:
    tid = tenant["id"]
    q_norm = normalize_name(query)
    if not q_norm:
        return []
    qvec = None
    try:
        vecs = llm.embed(tenant, [query])
        qvec = vecs[0] if vecs else None
    except ProviderError:
        qvec = None
    scope_sql, scope_params = _scope_clause(scope, "d")
    like_terms = [t for t in q_norm.split() if len(t) >= 2][:8]
    params: dict[str, Any] = {"t": tid, "q": q_norm, "lim": max(k * 3, 15), **scope_params}
    term_sql = " OR ".join(f"p.search_text LIKE :lt{i}" for i in range(len(like_terms))) or "false"
    for i, t in enumerate(like_terms):
        params[f"lt{i}"] = f"%{t}%"
    with tenant_conn(tid) as c:
        prod_kw = rows(c, f"""
            SELECT p.*, d.title AS document_title,
                   word_similarity(:q, p.search_text) + 0.05 * (
                     {' + '.join(f"(p.search_text LIKE :lt{i})::int" for i in range(len(like_terms))) or '0'}) AS s
            FROM products p JOIN documents d ON d.id = p.source_document_id
            WHERE p.tenant_id = :t AND d.enabled AND d.status = 'ready' AND p.status IN ('active','needs_review','conflict')
              AND (p.search_text % :q OR word_similarity(:q, p.search_text) > 0.3 OR {term_sql}) {scope_sql}
            ORDER BY s DESC LIMIT :lim""", **params)
        chunk_kw = rows(c, f"""
            SELECT ch.id, ch.content, ch.source_ref, ch.document_id, d.title AS document_title,
                   ts_rank(ch.tsv, plainto_tsquery('simple', :q)) + word_similarity(:q, f_unaccent(ch.content)) AS s
            FROM chunks ch JOIN documents d ON d.id = ch.document_id
            WHERE ch.tenant_id = :t AND d.enabled AND d.status = 'ready'
              AND (ch.tsv @@ plainto_tsquery('simple', :q) OR word_similarity(:q, f_unaccent(ch.content)) > 0.35) {scope_sql}
            ORDER BY s DESC LIMIT :lim""", **params)
        prod_vec, chunk_vec = [], []
        if qvec is not None:
            params["v"] = vec_literal(qvec)
            prod_vec = rows(c, f"""
                SELECT p.*, d.title AS document_title, 1 - (p.embedding <=> CAST(:v AS vector)) AS s
                FROM products p JOIN documents d ON d.id = p.source_document_id
                WHERE p.tenant_id = :t AND d.enabled AND d.status = 'ready' AND p.embedding IS NOT NULL
                  AND p.status IN ('active','needs_review','conflict') {scope_sql}
                ORDER BY p.embedding <=> CAST(:v AS vector) LIMIT :lim""", **params)
            chunk_vec = rows(c, f"""
                SELECT ch.id, ch.content, ch.source_ref, ch.document_id, d.title AS document_title,
                       1 - (ch.embedding <=> CAST(:v AS vector)) AS s
                FROM chunks ch JOIN documents d ON d.id = ch.document_id
                WHERE ch.tenant_id = :t AND d.enabled AND d.status = 'ready' AND ch.embedding IS NOT NULL {scope_sql}
                ORDER BY ch.embedding <=> CAST(:v AS vector) LIMIT :lim""", **params)

    fused: dict[str, dict[str, Any]] = {}

    def add(items: list[dict[str, Any]], kind: str, weight: float, min_sim: float | None = None) -> None:
        for rank, it in enumerate(items):
            if min_sim is not None and float(it.get("s") or 0) < min_sim:
                continue
            key = f"{kind}:{it['id']}"
            entry = fused.setdefault(key, {"kind": kind, "item": it, "score": 0.0})
            entry["score"] += weight / (60 + rank)

    add(prod_kw, "product", 1.3)
    add(chunk_kw, "chunk", 1.0)
    add(prod_vec, "product", 1.0, min_sim=0.25)
    add(chunk_vec, "chunk", 0.8, min_sim=0.25)

    ranked = sorted(fused.values(), key=lambda e: e["score"], reverse=True)[:k]
    stale = _stale_prices(tid) if any(e["kind"] == "chunk" for e in ranked) else set()
    out: list[Source] = []
    for e in ranked:
        it = e["item"]
        if e["kind"] == "product":
            line, trusted = product_line(it)
            out.append(Source(sid="", kind="product", text=line, document_id=it["source_document_id"],
                              document_title=it.get("document_title") or "", source_ref=it.get("source_ref") or "",
                              product_id=it["id"], status=it["status"], trusted_price=trusted, score=e["score"]))
        else:
            out.append(Source(sid="", kind="chunk", text=_mask_stale(it["content"][:1200], stale), document_id=it["document_id"],
                              document_title=it.get("document_title") or "", source_ref=it.get("source_ref") or "",
                              score=e["score"]))
    for i, s in enumerate(out, start=1):
        s.sid = f"S{i}"
    return out


def _stale_prices(tenant_id: int) -> set[Decimal]:
    """Giá cũ / mâu thuẫn / chưa xác nhận (trừ khi trùng với một giá đang có hiệu lực)."""
    with tenant_conn(tenant_id) as c:
        ps = rows(c, """SELECT p.price, p.status, p.issues FROM products p JOIN documents d ON d.id = p.source_document_id
                        WHERE p.tenant_id = :t AND p.price IS NOT NULL""", t=tenant_id)
    good: set[Decimal] = set()
    bad: set[Decimal] = set()
    for p in ps:
        v = Decimal(str(p["price"])).quantize(Decimal(1))
        untrusted = p["status"] in ("superseded", "conflict", "disabled") or any(
            i.get("type") in ("price_unverified", "conflict") for i in (p["issues"] or []))
        (bad if untrusted else good).add(v)
    return bad - good


def _mask_stale(text: str, stale: set[Decimal]) -> str:
    """Che giá cũ trong đoạn tài liệu gốc để AI không dùng nhầm giá đã hết hiệu lực."""
    if not stale:
        return text

    def repl(m: re.Match) -> str:
        v = parse_money_match(m)
        if v is not None and Decimal(v).quantize(Decimal(1)) in stale and (m.group("unit") or re.fullmatch(r"\d{1,3}([.,\s]\d{3})+", m.group("num").strip())):
            return "[GIÁ CŨ ĐÃ BỊ THAY THẾ – BỎ QUA HOÀN TOÀN]"
        return m.group(0)
    return _MONEY_RE.sub(repl, text)
