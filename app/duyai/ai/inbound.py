"""Nhận sự kiện từ Chatwoot: xác thực → chống trùng → lưu → phát hiện người thật tiếp quản → xếp việc trả lời."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import text

from .. import redis_client, tenants
from ..chatwoot.events import ConversationEvent, MessageEvent, parse
from ..config import get_settings
from ..db import row, tenant_conn
from ..jobs.queue import enqueue
from ..security import verify_hmac_signature
from .pipeline import effective_mode, get_contact_settings, get_conv_state, upsert_conv_state
from .config_schema import effective_for_contact

log = logging.getLogger("duyai.inbound")


class WebhookRejected(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def handle(token: str, raw_body: bytes, headers: dict[str, str]) -> dict[str, Any]:
    tenant = tenants.get_by_webhook_token(token)
    if not tenant:
        raise WebhookRejected(404, "not found")
    secret = tenants.webhook_secret(tenant)
    if not secret:
        log.warning("Từ chối webhook vì tài khoản #%s chưa có secret ký webhook", tenant["id"])
        raise WebhookRejected(403, "webhook secret missing")
    timestamp = headers.get("x-chatwoot-timestamp")
    signature = headers.get("x-chatwoot-signature")
    if not verify_hmac_signature(secret, raw_body, signature, timestamp,
                                 max_age_seconds=get_settings().webhook_max_age_seconds):
        log.warning("Từ chối webhook có chữ ký không hợp lệ cho tài khoản #%s", tenant["id"])
        raise WebhookRejected(401, "invalid webhook signature")
    try:
        payload = json.loads(raw_body or b"{}")
    except json.JSONDecodeError as e:
        raise WebhookRejected(400, "invalid json") from e
    if not isinstance(payload, dict):
        raise WebhookRejected(400, "invalid payload")
    acc = (payload.get("account") or {}).get("id")
    if acc is not None and int(acc) != int(tenant["chatwoot_account_id"]):
        log.warning("Webhook sai tài khoản: token của #%s nhưng dữ liệu của #%s", tenant["chatwoot_account_id"], acc)
        raise WebhookRejected(403, "account mismatch")
    delivery = headers.get("x-chatwoot-delivery")
    if delivery and not redis_client.seen_once(f"delivery:{tenant['id']}:{delivery}"):
        return {"duplicate": True}

    ev = parse(payload)
    if ev is None:
        return {"ignored": payload.get("event")}
    if isinstance(ev, MessageEvent):
        return _on_message(tenant, ev)
    return _on_conversation(tenant, ev)


def _on_message(tenant: dict[str, Any], ev: MessageEvent) -> dict[str, Any]:
    tid = tenant["id"]
    with tenant_conn(tid) as c:
        ins = row(c, """INSERT INTO messages(tenant_id, chatwoot_message_id, conversation_id, contact_id, inbox_id, direction, sender_type,
                                             sender_id, private, content, attachments, created_at_cw)
                        VALUES (:t, :m, :c, :ct, :i, :d, :st, :sid, :p, :x, CAST(:a AS jsonb), :ts)
                        ON CONFLICT (tenant_id, chatwoot_message_id) DO NOTHING RETURNING id""",
                  t=tid, m=ev.message_id, c=ev.conversation_id, ct=ev.contact_id, i=ev.inbox_id, d=ev.direction,
                  st=ev.sender_type, sid=ev.sender_id, p=ev.private, x=ev.content[:8000],
                  a=json.dumps(ev.attachments, ensure_ascii=False), ts=ev.created_at)
    if not ins:
        if ev.raw_event == "message_updated":
            with tenant_conn(tid) as c:
                c.execute(text("UPDATE messages SET content = :x WHERE tenant_id = :t AND chatwoot_message_id = :m"),
                          {"x": ev.content[:8000], "t": tid, "m": ev.message_id})
        return {"duplicate": True}

    state_fields: dict[str, Any] = {"contact_id": ev.contact_id, "inbox_id": ev.inbox_id}
    if ev.conversation_status:
        state_fields["cw_status"] = ev.conversation_status
    upsert_conv_state(tid, ev.conversation_id, **state_fields)

    # Tin do chính bot gửi (hoặc ghi chú nội bộ): không bao giờ coi là tin đến mới
    if ev.direction == "out":
        # Chatwoot gửi tin chào/template với sender_type=user nhưng sender_id rỗng;
        # đó không phải nhân viên thật, không được bật tiếp quản.
        if ev.sender_type == "user" and ev.sender_id is not None and not ev.private:
            _on_human_reply(tenant, ev)
        return {"stored": True, "direction": "out"}
    if ev.sender_type != "contact" or ev.private:
        return {"stored": True, "ignored": "not from contact"}
    if tenant["status"] != "active":
        # AI tạm dừng: vẫn xếp việc để đưa hội thoại sang "open" cho nhân viên (không trả lời)
        enqueue("reply", {"conversation_id": ev.conversation_id}, tenant_id=tid,
                dedupe_key=f"reply:{tid}:{ev.conversation_id}", delay=0, debounce=True, max_attempts=2)
        return {"stored": True, "ai": "inactive"}
    enqueue("reply", {"conversation_id": ev.conversation_id}, tenant_id=tid,
            dedupe_key=f"reply:{tid}:{ev.conversation_id}", delay=get_settings().debounce_seconds, debounce=True, max_attempts=2)
    return {"stored": True, "queued": True}


def _on_human_reply(tenant: dict[str, Any], ev: MessageEvent) -> None:
    """Nhân viên trả lời trực tiếp. Ở chế độ Tự động: AI dừng (người thật tiếp quản)."""
    tid = tenant["id"]
    now = datetime.now(timezone.utc)
    state = get_conv_state(tid, ev.conversation_id)
    eff = effective_for_contact(tenants.get_config(tid), get_contact_settings(tid, ev.contact_id))
    mode, _ = effective_mode(tenant, eff, state)
    fields: dict[str, Any] = {"last_human_at": now}
    if mode == "auto" and not state.get("takeover"):
        fields.update(takeover=True, takeover_at=now, takeover_by=f"user:{ev.sender_id}", takeover_reason="Nhân viên trả lời trực tiếp")
    upsert_conv_state(tid, ev.conversation_id, **fields)
    with tenant_conn(tid) as c:
        c.execute(text("""UPDATE drafts SET status = CASE WHEN trim(content) = trim(:x) THEN 'sent' ELSE 'superseded' END,
                          decided_by = :u, decided_at = now(), final_content = :x
                          WHERE tenant_id = :t AND conversation_id = :c AND status = 'pending'"""),
                  {"x": ev.content, "u": f"user:{ev.sender_id}", "t": tid, "c": ev.conversation_id})


def _on_conversation(tenant: dict[str, Any], ev: ConversationEvent) -> dict[str, Any]:
    fields: dict[str, Any] = {"cw_status": ev.status, "contact_id": ev.contact_id, "inbox_id": ev.inbox_id}
    if ev.status == "resolved":
        # Hội thoại kết thúc: lần sau khách nhắn lại thì AI hoạt động bình thường
        fields.update(takeover=False, takeover_reason=None)
    upsert_conv_state(tenant["id"], ev.conversation_id, **{k: v for k, v in fields.items() if v is not None or k == "takeover_reason"})
    return {"conversation": ev.status}
