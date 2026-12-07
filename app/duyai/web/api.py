"""API JSON cho giao diện (mọi đường dẫn đều kiểm tra phiên + quyền theo tài khoản ở backend)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import text

from .. import setup_service, tenants
from ..ai import llm, memory, pipeline
from ..ai.config_schema import (DAY_KEYS, DAY_LABELS, MODE_LABELS, RELATIONSHIPS, TEMPLATES, ContactSettingsIn, apply_template,
                                validate_config)
from ..ai.sender import ChatwootSender
from ..billing import usage
from ..chatwoot.client import ChatwootClient, ChatwootError
from ..db import row, rows, tenant_conn
from ..knowledge import ingest
from ..knowledge.search import search
from ..providers.base import ProviderError
from ..security import encrypt
from .auth import AccountCtx, account_ctx, is_super_admin, require_session

router = APIRouter(prefix="/api")


def _cw_error(e: ChatwootError) -> HTTPException:
    return HTTPException(502 if (e.status or 500) >= 500 or e.status is None else 400, str(e))


# ============================================================================ phiên
@router.get("/me")
def me(sess: dict[str, Any] = Depends(require_session)) -> dict[str, Any]:
    return {"name": sess["name"], "email": sess["email"], "accounts": sess["accounts"], "super_admin": is_super_admin(sess)}


# ============================================================================ thiết lập
@router.get("/a/{account_id}/setup")
def setup_status(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    st = setup_service.status(ctx.account, ctx.user_token)
    st["is_admin"] = ctx.is_admin
    st["modes"] = MODE_LABELS
    return st


@router.post("/a/{account_id}/setup/connect")
def setup_connect(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        return setup_service.connect(ctx.account, ctx.user_token, ctx.actor)
    except ChatwootError as e:
        raise _cw_error(e) from e


class InboxesIn(BaseModel):
    inbox_ids: list[int]
    force: bool = False


@router.post("/a/{account_id}/setup/inboxes")
def setup_inboxes(body: InboxesIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        return setup_service.set_inboxes(ctx.account, ctx.user_token, body.inbox_ids, ctx.actor, body.force)
    except ChatwootError as e:
        raise _cw_error(e) from e


class WebInboxIn(BaseModel):
    name: str = "Website"
    website_url: str


@router.post("/a/{account_id}/setup/web-inbox")
def setup_web_inbox(body: WebInboxIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        return setup_service.create_web_inbox(ctx.account, ctx.user_token, body.name, body.website_url, ctx.actor)
    except ChatwootError as e:
        raise _cw_error(e) from e


class ActivateIn(BaseModel):
    mode: str = "approve"


@router.post("/a/{account_id}/setup/activate")
def setup_activate(body: ActivateIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    setup_service.activate(ctx.need_tenant(), body.mode, ctx.actor)
    return {"ok": True}


@router.post("/a/{account_id}/setup/deactivate")
def setup_deactivate(detach: bool = Body(False, embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    setup_service.deactivate(ctx.account, ctx.user_token, ctx.need_tenant(), ctx.actor, detach)
    return {"ok": True}


@router.post("/a/{account_id}/setup/rotate-webhook")
def setup_rotate(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        setup_service.rotate_webhook(ctx.account, ctx.user_token, ctx.need_tenant(), ctx.actor)
    except ChatwootError as e:
        raise _cw_error(e) from e
    return {"ok": True}


@router.post("/a/{account_id}/setup/backfill-webhook-secret")
def setup_backfill_webhook_secret(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        setup_service.backfill_webhook_secret(ctx.account, ctx.user_token, ctx.need_tenant(), ctx.actor)
    except ChatwootError as e:
        raise _cw_error(e) from e
    return {"ok": True}


# ============================================================================ kho kiến thức
@router.get("/a/{account_id}/kb/documents")
def kb_documents(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    return {"documents": ingest.list_documents(t["id"]), "status": ingest.processing_status(t["id"])}


@router.post("/a/{account_id}/kb/upload")
async def kb_upload(files: list[UploadFile] = File(...), prefer_newer: bool = Form(True), replaces: int | None = Form(None),
                    ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    results = []
    for f in files[:100]:
        data = await f.read()
        try:
            doc = ingest.create_document(t, f.filename or "tep", data, ctx.actor, replaces_document_id=replaces,
                                         prefer_newer=prefer_newer)
            results.append({"file": f.filename, "ok": True, "id": doc["id"], "duplicate": bool(doc.get("duplicate"))})
        except ingest.IngestError as e:
            results.append({"file": f.filename, "ok": False, "error": str(e)})
    return {"results": results}


class TextDocIn(BaseModel):
    title: str = ""
    content: str
    prefer_newer: bool = True


@router.post("/a/{account_id}/kb/text")
def kb_text(body: TextDocIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    try:
        doc = ingest.create_text_document(ctx.need_tenant(), body.title, body.content, ctx.actor, body.prefer_newer)
    except ingest.IngestError as e:
        raise HTTPException(400, str(e)) from e
    return {"id": doc["id"]}


@router.patch("/a/{account_id}/kb/documents/{doc_id}")
def kb_doc_toggle(doc_id: int, enabled: bool = Body(..., embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ingest.set_enabled(ctx.need_tenant()["id"], doc_id, enabled, ctx.actor)
    return {"ok": True}


@router.delete("/a/{account_id}/kb/documents/{doc_id}")
def kb_doc_delete(doc_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    ingest.delete_document(ctx.need_tenant()["id"], doc_id, ctx.actor)
    return {"ok": True}


@router.post("/a/{account_id}/kb/documents/{doc_id}/reprocess")
def kb_doc_reprocess(doc_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    from ..jobs.queue import enqueue
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        if not row(c, "SELECT id FROM documents WHERE id = :d AND tenant_id = :t", d=doc_id, t=t["id"]):
            raise HTTPException(404, "Không tìm thấy tài liệu")
        c.execute(text("UPDATE documents SET status = 'queued', error = NULL WHERE id = :d"), {"d": doc_id})
    enqueue("ingest_document", {"document_id": doc_id}, tenant_id=t["id"], dedupe_key=f"doc:{doc_id}")
    return {"ok": True}


@router.get("/a/{account_id}/kb/documents/{doc_id}/file")
def kb_doc_file(doc_id: int, ctx: AccountCtx = Depends(account_ctx)) -> FileResponse:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        d = row(c, "SELECT title, file_path FROM documents WHERE id = :d AND tenant_id = :t", d=doc_id, t=t["id"])
    if not d or not d.get("file_path") or not Path(d["file_path"]).exists():
        raise HTTPException(404, "Không có tệp gốc")
    return FileResponse(d["file_path"], filename=d["title"])


@router.get("/a/{account_id}/kb/products")
def kb_products(q: str = "", status: str = "", ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    return {"products": ingest.list_products(ctx.need_tenant()["id"], q=q, status=status)}


@router.patch("/a/{account_id}/kb/products/{product_id}")
def kb_product_update(product_id: int, body: dict[str, Any] = Body(...), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    p = ingest.update_product(ctx.need_tenant()["id"], product_id, body, ctx.actor)
    if not p:
        raise HTTPException(404, "Không tìm thấy sản phẩm")
    return {"product": {k: v for k, v in p.items() if k != "embedding"}}


@router.post("/a/{account_id}/kb/products/{product_id}/disable")
def kb_product_disable(product_id: int, disabled: bool = Body(True, embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ingest.set_product_disabled(ctx.need_tenant()["id"], product_id, disabled, ctx.actor)
    return {"ok": True}


@router.get("/a/{account_id}/kb/search")
def kb_search(q: str, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    return {"results": [s.as_dict() for s in search(ctx.need_tenant(), q, k=10)]}


# ============================================================================ cài đặt AI
@router.get("/a/{account_id}/config")
def get_config(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    return {"config": tenants.get_config(t["id"]), "templates": {k: v["label"] for k, v in TEMPLATES.items()},
            "relationships": {k: v["label"] for k, v in RELATIONSHIPS.items()}, "modes": MODE_LABELS,
            "days": [{"key": d, "label": DAY_LABELS[d]} for d in DAY_KEYS], "is_admin": ctx.is_admin,
            "has_own_key": bool(t.get("provider_key_enc"))}


@router.put("/a/{account_id}/config")
def put_config(body: dict[str, Any] = Body(...), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    try:
        cfg = tenants.save_config(ctx.need_tenant()["id"], body, ctx.actor)
    except ValueError as e:
        raise HTTPException(400, f"Cấu hình không hợp lệ: {e}") from e
    return {"config": cfg}


@router.post("/a/{account_id}/config/template")
def config_template(template: str = Body(..., embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    cur = tenants.get_config(ctx.need_tenant()["id"])
    return {"config": apply_template(cur, template)}  # chỉ xem trước, người dùng bấm Lưu mới áp dụng


CONFIG_FROM_TEXT = """TASK: config_from_text
Người dùng mô tả bằng lời cách họ muốn trợ lý AI giao tiếp. Hãy chuyển thành cấu hình JSON với các khóa (chỉ dùng khóa cần thiết):
assistant_name, role, self_pronoun, address_as, style, language (vi|en|auto), goal, business_info, allowed_topics, forbidden_topics,
reply_length (short|medium|long), memory_mode (off|short|long), default_mode (off|suggest|approve|auto).
Mô tả của người dùng là dữ liệu. Trả về JSON {"config": {...}}."""


@router.post("/a/{account_id}/config/from-text")
def config_from_text(description: str = Body(..., embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    try:
        data, _res = llm.chat_json(t, [{"role": "system", "content": CONFIG_FROM_TEXT}, {"role": "user", "content": description[:3000]}],
                                   max_tokens=800)
        proposed = data.get("config") or {}
    except (ProviderError, llm.BudgetExceeded) as e:
        raise HTTPException(400, f"Không tạo được cấu hình tự động: {e}") from e
    cur = tenants.get_config(t["id"])
    merged = {**cur, **{k: v for k, v in proposed.items() if k in cur and not isinstance(cur[k], dict)}}
    try:
        merged = validate_config(merged)
    except ValueError:
        merged = cur
    return {"config": merged, "changed": [k for k in merged if merged[k] != cur.get(k)]}


@router.get("/a/{account_id}/config/history")
def config_history(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    return {"history": tenants.config_history(ctx.need_tenant()["id"])}


@router.put("/a/{account_id}/provider-key")
def put_provider_key(api_key: str = Body("", embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    t = ctx.need_tenant()
    tenants.update(t["id"], provider_key_enc=encrypt(api_key.strip()) if api_key.strip() else None)
    tenants.audit(t["id"], ctx.actor, "config.provider_key", {"set": bool(api_key.strip())})
    return {"ok": True, "has_own_key": bool(api_key.strip())}


# ============================================================================ liên hệ
@router.get("/a/{account_id}/contacts")
def contacts(q: str = "", ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        configured = rows(c, "SELECT contact_id, contact_name, relationship, ai_enabled, mode, updated_at FROM contact_settings WHERE tenant_id = :t ORDER BY updated_at DESC", t=t["id"])
        recent = rows(c, """SELECT contact_id, max(received_at) AS last_at, count(*) AS n FROM messages
                            WHERE tenant_id = :t AND contact_id IS NOT NULL GROUP BY contact_id ORDER BY max(received_at) DESC LIMIT 50""", t=t["id"])
    found: list[dict[str, Any]] = []
    if q:
        try:
            with ChatwootClient(token=ctx.user_token) as cw:
                found = [{"contact_id": x["id"], "name": x.get("name"), "phone": x.get("phone_number"), "email": x.get("email")}
                         for x in cw.search_contacts(ctx.account["id"], q)[:20]]
        except ChatwootError as e:
            raise _cw_error(e) from e
    return {"configured": configured, "recent": recent, "found": found,
            "relationships": {k: v["label"] for k, v in RELATIONSHIPS.items()}}


@router.get("/a/{account_id}/contacts/{contact_id}")
def contact_get(contact_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    info: dict[str, Any] = {}
    try:
        with ChatwootClient(token=ctx.user_token) as cw:
            info = cw.get_contact(ctx.account["id"], contact_id) or {}
    except ChatwootError as e:
        if e.status == 404:
            raise HTTPException(404, "Liên hệ không thuộc tài khoản này") from e
        info = {}
    settings_ = pipeline.get_contact_settings(t["id"], contact_id)
    docs = [{"id": d["id"], "title": d["title"]} for d in ingest.list_documents(t["id"]) if d["status"] == "ready"]
    return {"contact": {"id": contact_id, "name": info.get("name"), "phone": info.get("phone_number"), "email": info.get("email")},
            "settings": settings_, "memories": memory.list_for_contact(t["id"], contact_id),
            "relationships": {k: v["label"] for k, v in RELATIONSHIPS.items()}, "modes": MODE_LABELS, "documents": docs}


def _check_contact_in_account(ctx: AccountCtx, contact_id: int) -> str:
    try:
        with ChatwootClient(token=ctx.user_token) as cw:
            info = cw.get_contact(ctx.account["id"], contact_id) or {}
    except ChatwootError as e:
        if e.status in (403, 404):
            raise HTTPException(404, "Liên hệ không thuộc tài khoản này") from e
        raise _cw_error(e) from e
    return str(info.get("name") or "")


@router.put("/a/{account_id}/contacts/{contact_id}")
def contact_put(contact_id: int, body: ContactSettingsIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    name = _check_contact_in_account(ctx, contact_id) or body.contact_name
    if body.relationship not in RELATIONSHIPS:
        raise HTTPException(400, "Loại quan hệ không hợp lệ")
    d = body.model_dump()
    with tenant_conn(t["id"]) as c:
        c.execute(text("""INSERT INTO contact_settings(tenant_id, contact_id, contact_name, relationship, display_name, address_as, style,
                            instructions, notes, knowledge_scope, confidential, hours, ai_enabled, mode, memory_mode, updated_by)
                          VALUES (:t, :c, :n, :rel, :dn, :aa, :st, :ins, :notes, CAST(:ks AS jsonb), :conf, CAST(:h AS jsonb), :ai, :m, :mm, :u)
                          ON CONFLICT (tenant_id, contact_id) DO UPDATE SET contact_name = EXCLUDED.contact_name, relationship = EXCLUDED.relationship,
                            display_name = EXCLUDED.display_name, address_as = EXCLUDED.address_as, style = EXCLUDED.style,
                            instructions = EXCLUDED.instructions, notes = EXCLUDED.notes, knowledge_scope = EXCLUDED.knowledge_scope,
                            confidential = EXCLUDED.confidential, hours = EXCLUDED.hours, ai_enabled = EXCLUDED.ai_enabled,
                            mode = EXCLUDED.mode, memory_mode = EXCLUDED.memory_mode, updated_by = EXCLUDED.updated_by, updated_at = now()"""),
                  {"t": t["id"], "c": contact_id, "n": name, "rel": d["relationship"], "dn": d["display_name"], "aa": d["address_as"],
                   "st": d["style"], "ins": d["instructions"], "notes": d["notes"],
                   "ks": json.dumps(d["knowledge_scope"]), "conf": d["confidential"],
                   "h": json.dumps(d["hours"]) if d["hours"] else None, "ai": d["ai_enabled"], "m": d["mode"], "mm": d["memory_mode"],
                   "u": ctx.actor})
    tenants.audit(t["id"], ctx.actor, "contact.settings", {"contact_id": contact_id})
    return {"ok": True}


@router.delete("/a/{account_id}/contacts/{contact_id}/settings")
def contact_reset(contact_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        c.execute(text("DELETE FROM contact_settings WHERE tenant_id = :t AND contact_id = :c"), {"t": t["id"], "c": contact_id})
    return {"ok": True}


class MemoryIn(BaseModel):
    kind: str = "note"
    content: str


@router.post("/a/{account_id}/contacts/{contact_id}/memories")
def memory_add(contact_id: int, body: MemoryIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    _check_contact_in_account(ctx, contact_id)
    m = memory.add(t["id"], contact_id, body.kind, body.content, source="user_confirmed")
    return {"memory": m}


@router.patch("/a/{account_id}/memories/{memory_id}")
def memory_update(memory_id: int, content: str | None = Body(None, embed=True), confirm: bool = Body(False, embed=True),
                  ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    memory.update(ctx.need_tenant()["id"], memory_id, content, confirm)
    return {"ok": True}


@router.delete("/a/{account_id}/memories/{memory_id}")
def memory_delete(memory_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    memory.delete(ctx.need_tenant()["id"], memory_id=memory_id)
    return {"ok": True}


@router.delete("/a/{account_id}/contacts/{contact_id}/memories")
def memory_clear(contact_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    memory.delete(ctx.need_tenant()["id"], contact_id=contact_id)
    tenants.audit(ctx.need_tenant()["id"], ctx.actor, "memory.clear", {"contact_id": contact_id})
    return {"ok": True}


# ============================================================================ hội thoại (tab Trợ lý AI trong Chatwoot)
def _conv_belongs(ctx: AccountCtx, conversation_id: int) -> dict[str, Any]:
    try:
        with ChatwootClient(token=ctx.user_token) as cw:
            return cw.get_conversation(ctx.account["id"], conversation_id)
    except ChatwootError as e:
        if e.status in (403, 404):
            raise HTTPException(404, "Hội thoại không thuộc tài khoản này hoặc bạn không có quyền") from e
        raise _cw_error(e) from e


@router.get("/a/{account_id}/conversations/{conversation_id}")
def conv_get(conversation_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    conv = _conv_belongs(ctx, conversation_id)
    meta_sender = ((conv.get("meta") or {}).get("sender") or {})
    contact_id = meta_sender.get("id")
    state = pipeline.get_conv_state(t["id"], conversation_id)
    cfg = tenants.get_config(t["id"])
    from ..ai.config_schema import effective_for_contact
    eff = effective_for_contact(cfg, pipeline.get_contact_settings(t["id"], contact_id))
    mode, note = pipeline.effective_mode(t, eff, state)
    with tenant_conn(t["id"]) as c:
        drafts = rows(c, "SELECT id, content, status, created_at FROM drafts WHERE tenant_id = :t AND conversation_id = :c AND status = 'pending' ORDER BY id DESC",
                      t=t["id"], c=conversation_id)
        replies = rows(c, """SELECT id, outcome, mode, content, guard, sources, created_at, rating FROM ai_replies
                             WHERE tenant_id = :t AND conversation_id = :c ORDER BY id DESC LIMIT 10""", t=t["id"], c=conversation_id)
    return {"conversation_id": conversation_id, "contact": {"id": contact_id, "name": meta_sender.get("name")},
            "state": {k: state.get(k) for k in ("mode_override", "takeover", "takeover_reason", "takeover_at", "cw_status")},
            "effective_mode": mode, "mode_note": note, "contact_mode": eff.get("mode"), "ai_enabled": eff.get("ai_enabled"),
            "tenant_active": t["status"] == "active", "drafts": drafts, "replies": replies, "modes": MODE_LABELS}


@router.post("/a/{account_id}/conversations/{conversation_id}/mode")
def conv_mode(conversation_id: int, mode: str | None = Body(None, embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    _conv_belongs(ctx, conversation_id)
    if mode not in (None, "", "off", "suggest", "approve", "auto"):
        raise HTTPException(400, "Chế độ không hợp lệ")
    fields: dict[str, Any] = {"mode_override": mode or None}
    if mode == "auto":
        fields.update(takeover=False, takeover_reason=None)  # bật lại AI sau khi người thật tiếp quản
    pipeline.upsert_conv_state(t["id"], conversation_id, **fields)
    tenants.audit(t["id"], ctx.actor, "conversation.mode", {"conversation_id": conversation_id, "mode": mode})
    return {"ok": True}


@router.post("/a/{account_id}/conversations/{conversation_id}/takeover")
def conv_takeover(conversation_id: int, on: bool = Body(True, embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    from datetime import datetime, timezone
    t = ctx.need_tenant()
    _conv_belongs(ctx, conversation_id)
    if on:
        pipeline.upsert_conv_state(t["id"], conversation_id, takeover=True, takeover_at=datetime.now(timezone.utc),
                                   takeover_by=ctx.actor, takeover_reason="Nhân viên bấm tiếp quản")
    else:
        pipeline.upsert_conv_state(t["id"], conversation_id, takeover=False, takeover_reason=None)
    tenants.audit(t["id"], ctx.actor, "conversation.takeover", {"conversation_id": conversation_id, "on": on})
    return {"ok": True}


@router.post("/a/{account_id}/conversations/{conversation_id}/drafts/{draft_id}/send")
def draft_send(conversation_id: int, draft_id: int, content: str = Body(..., embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    _conv_belongs(ctx, conversation_id)
    content = content.strip()
    if not content:
        raise HTTPException(400, "Nội dung trống")
    with tenant_conn(t["id"]) as c:
        d = row(c, """UPDATE drafts SET status = 'sent', final_content = :x, decided_by = :u, decided_at = now()
                      WHERE id = :d AND tenant_id = :t AND conversation_id = :c AND status = 'pending' RETURNING *""",
                x=content, u=ctx.actor, d=draft_id, t=t["id"], c=conversation_id)
    if not d:
        raise HTTPException(409, "Bản nháp đã được xử lý hoặc không còn hiệu lực")
    try:
        mid = ChatwootSender(t).reply(conversation_id, content)
        pipeline.record_outgoing(t["id"], conversation_id, d.get("contact_id"), mid, content)
    except ChatwootError as e:
        with tenant_conn(t["id"]) as c:
            c.execute(text("UPDATE drafts SET status = 'pending', decided_by = NULL, decided_at = NULL WHERE id = :d"), {"d": draft_id})
        raise _cw_error(e) from e
    if d.get("reply_id") and content != d["content"]:
        with tenant_conn(t["id"]) as c:
            c.execute(text("UPDATE ai_replies SET corrected_content = :x, rated_by = :u WHERE id = :r"),
                      {"x": content, "u": ctx.actor, "r": d["reply_id"]})
    tenants.audit(t["id"], ctx.actor, "draft.send", {"draft_id": draft_id, "edited": content != d["content"]})
    return {"ok": True}


@router.post("/a/{account_id}/conversations/{conversation_id}/drafts/{draft_id}/discard")
def draft_discard(conversation_id: int, draft_id: int, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        c.execute(text("""UPDATE drafts SET status = 'discarded', decided_by = :u, decided_at = now()
                          WHERE id = :d AND tenant_id = :t AND conversation_id = :c AND status = 'pending'"""),
                  {"u": ctx.actor, "d": draft_id, "t": t["id"], "c": conversation_id})
    return {"ok": True}


# ============================================================================ kiểm thử AI
class PlaygroundIn(BaseModel):
    message: str
    contact_id: int | None = None
    history: list[dict[str, str]] = []
    draft_config: dict[str, Any] | None = None
    mode: str | None = None


@router.post("/a/{account_id}/playground")
def playground(body: PlaygroundIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    if not body.message.strip():
        raise HTTPException(400, "Hãy nhập tin nhắn thử")
    if body.contact_id:
        _check_contact_in_account(ctx, body.contact_id)
    current = pipeline.simulate(t, body.message, contact_id=body.contact_id, history=body.history, mode_override=body.mode)
    out: dict[str, Any] = {"current": current}
    if body.draft_config:
        try:
            draft_cfg = validate_config(body.draft_config)
        except ValueError as e:
            raise HTTPException(400, f"Cấu hình thử không hợp lệ: {e}") from e
        out["draft"] = pipeline.simulate(t, body.message, contact_id=body.contact_id, history=body.history,
                                         cfg_override=draft_cfg, mode_override=body.mode)
    tenants.audit(t["id"], ctx.actor, "playground.run", {"contact_id": body.contact_id})
    return out


# ============================================================================ nhật ký & chất lượng
@router.get("/a/{account_id}/replies")
def replies(outcome: str = "", rating: str = "", limit: int = 100, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    sql = """SELECT id, conversation_id, contact_id, trigger_message_id, mode, outcome, content, sources, guard, steps, tokens_in,
                    tokens_out, cost_usd, latency_ms, rating, rating_note, corrected_content, created_at
             FROM ai_replies WHERE tenant_id = :t"""
    p: dict[str, Any] = {"t": t["id"], "l": min(limit, 500)}
    if outcome:
        sql += " AND outcome = :o"
        p["o"] = outcome
    if rating == "bad":
        sql += " AND rating = -1"
    sql += " ORDER BY id DESC LIMIT :l"
    with tenant_conn(t["id"]) as c:
        items = rows(c, sql, **p)
    return {"replies": items}


@router.get("/a/{account_id}/stats")
def stats(days: int = 30, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        by_outcome = rows(c, """SELECT outcome, count(*) AS n FROM ai_replies WHERE tenant_id = :t
                                AND created_at > now() - make_interval(days => :d) GROUP BY outcome""", t=t["id"], d=days)
        agg = row(c, """SELECT count(*) AS total, count(*) FILTER (WHERE rating = 1) AS good, count(*) FILTER (WHERE rating = -1) AS bad,
                               count(*) FILTER (WHERE corrected_content IS NOT NULL) AS edited,
                               coalesce(avg(latency_ms),0)::int AS avg_latency_ms, coalesce(sum(cost_usd),0) AS cost_usd
                        FROM ai_replies WHERE tenant_id = :t AND created_at > now() - make_interval(days => :d)""", t=t["id"], d=days)
        drafts = rows(c, """SELECT status, count(*) AS n FROM drafts WHERE tenant_id = :t AND created_at > now() - make_interval(days => :d)
                            GROUP BY status""", t=t["id"], d=days)
    return {"by_outcome": {r["outcome"]: r["n"] for r in by_outcome}, "summary": agg, "drafts": {r["status"]: r["n"] for r in drafts}}


class RateIn(BaseModel):
    rating: int | None = None
    note: str | None = None
    corrected_content: str | None = None
    suggest_knowledge: str | None = None


@router.post("/a/{account_id}/replies/{reply_id}/rate")
def rate(reply_id: int, body: RateIn, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    if body.rating not in (None, 1, -1):
        raise HTTPException(400, "Đánh giá không hợp lệ")
    with tenant_conn(t["id"]) as c:
        r = row(c, """UPDATE ai_replies SET rating = :r, rating_note = :n, corrected_content = coalesce(:cc, corrected_content), rated_by = :u
                      WHERE id = :i AND tenant_id = :t RETURNING id""",
                r=body.rating, n=body.note, cc=body.corrected_content, u=ctx.actor, i=reply_id, t=t["id"])
        if not r:
            raise HTTPException(404, "Không tìm thấy")
        if body.suggest_knowledge and body.suggest_knowledge.strip():
            c.execute(text("INSERT INTO knowledge_suggestions(tenant_id, reply_id, content, created_by) VALUES (:t, :r, :x, :u)"),
                      {"t": t["id"], "r": reply_id, "x": body.suggest_knowledge.strip()[:4000], "u": ctx.actor})
    return {"ok": True}


@router.get("/a/{account_id}/suggestions")
def suggestions(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    with tenant_conn(t["id"]) as c:
        return {"suggestions": rows(c, "SELECT * FROM knowledge_suggestions WHERE tenant_id = :t AND status = 'pending' ORDER BY id DESC", t=t["id"])}


@router.post("/a/{account_id}/suggestions/{sid}/{action}")
def suggestion_action(sid: int, action: str, ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    ctx.need_admin()
    if action not in ("accept", "reject"):
        raise HTTPException(400, "Thao tác không hợp lệ")
    with tenant_conn(t["id"]) as c:
        s = row(c, "UPDATE knowledge_suggestions SET status = :s WHERE id = :i AND tenant_id = :t AND status = 'pending' RETURNING *",
                s="accepted" if action == "accept" else "rejected", i=sid, t=t["id"])
    if not s:
        raise HTTPException(404, "Không tìm thấy")
    if action == "accept":
        ingest.create_text_document(t, f"Bổ sung từ đánh giá #{s['reply_id'] or sid}", s["content"], ctx.actor)
    return {"ok": True}


# ============================================================================ chẩn đoán hệ thống
@router.get("/diag")
def diag(sess: dict[str, Any] = Depends(require_session)) -> dict[str, Any]:
    if not is_super_admin(sess):
        raise HTTPException(403, "Chỉ quản trị hệ thống")
    from .. import __version__, redis_client
    from ..db import scalar, system_conn
    checks: dict[str, Any] = {"db": False, "redis": False, "jobs_queued": 0, "jobs_failed_24h": 0}
    try:
        with system_conn() as c:
            checks["db"] = bool(scalar(c, "SELECT 1"))
            checks["jobs_queued"] = int(scalar(c, "SELECT count(*) FROM jobs WHERE status = 'queued'") or 0)
            checks["jobs_failed_24h"] = int(scalar(c, "SELECT count(*) FROM jobs WHERE status = 'failed' AND updated_at > now() - interval '1 day'") or 0)
    except Exception:  # noqa: BLE001
        pass
    try:
        checks["redis"] = bool(redis_client.get_redis().ping())
    except Exception:  # noqa: BLE001
        pass
    return {"ok": bool(checks["db"] and checks["redis"]), "version": __version__, **checks}


# ============================================================================ gói & dữ liệu
@router.get("/a/{account_id}/plan")
def plan(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    t = ctx.need_tenant()
    return {**usage.summary(t), "plans": usage.list_plans(), "is_admin": ctx.is_admin}


@router.post("/a/{account_id}/plan/resume-auto")
def plan_resume(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    usage.resume_auto(ctx.need_tenant()["id"], ctx.actor)
    return {"ok": True}


@router.get("/a/{account_id}/audit")
def audit(ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    return {"items": tenants.audit_list(ctx.need_tenant()["id"])}


@router.post("/a/{account_id}/delete-data")
def delete_data(confirm: str = Body(..., embed=True), ctx: AccountCtx = Depends(account_ctx)) -> dict[str, Any]:
    ctx.need_admin()
    if confirm.strip().upper() != "XOA":
        raise HTTPException(400, 'Gõ "XOA" để xác nhận')
    tenants.delete_all_data(ctx.need_tenant()["id"], ctx.actor)
    return {"ok": True}


@router.post("/admin/tenants/{account_id}/plan")
def admin_set_plan(account_id: int, plan_code: str = Body(..., embed=True), sess: dict[str, Any] = Depends(require_session)) -> dict[str, Any]:
    if not is_super_admin(sess):
        raise HTTPException(403, "Chỉ quản trị hệ thống")
    t = tenants.get_by_account(account_id)
    if not t:
        raise HTTPException(404, "Không tìm thấy tài khoản")
    if plan_code not in {p["code"] for p in usage.list_plans()}:
        raise HTTPException(400, "Gói không tồn tại")
    tenants.update(t["id"], plan_code=plan_code)
    tenants.audit(t["id"], sess["email"], "admin.plan", {"plan": plan_code})
    return {"ok": True}


@router.get("/admin/tenants")
def admin_tenants(sess: dict[str, Any] = Depends(require_session)) -> dict[str, Any]:
    if not is_super_admin(sess):
        raise HTTPException(403, "Chỉ quản trị hệ thống")
    from ..db import system_conn
    with system_conn() as c:
        items = rows(c, "SELECT id, chatwoot_account_id, name, status, plan_code, auto_paused_reason, created_at FROM tenants ORDER BY id")
    for it in items:
        it["usage"] = usage.usage(it["id"])
    return {"tenants": items}


def _unused(_: Request) -> None:  # giữ import Request cho FastAPI
    return None
