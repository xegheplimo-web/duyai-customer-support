"""Chuẩn hóa dữ liệu webhook của Chatwoot (Agent Bot / Webhook tài khoản) thành cấu trúc nội bộ."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


@dataclass
class MessageEvent:
    account_id: int
    message_id: int
    conversation_id: int          # display_id – chính là id dùng trong đường dẫn API
    inbox_id: int | None
    contact_id: int | None
    contact_name: str
    direction: str                # in | out
    sender_type: str              # contact | user | agent_bot | system
    sender_id: int | None
    private: bool
    content: str
    attachments: list[dict[str, Any]] = field(default_factory=list)
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    conversation_status: str | None = None
    raw_event: str = "message_created"


@dataclass
class ConversationEvent:
    account_id: int
    conversation_id: int
    status: str | None
    contact_id: int | None
    inbox_id: int | None
    event: str


def _ts(v: Any) -> datetime:
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v, tz=timezone.utc)
    if isinstance(v, str) and v:
        try:
            d = datetime.fromisoformat(v.replace("Z", "+00:00"))
            return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
        except ValueError:
            pass
    return datetime.now(timezone.utc)


def _contact_from_conv(conv: dict[str, Any]) -> tuple[int | None, str]:
    ci = conv.get("contact_inbox") or {}
    meta_sender = (conv.get("meta") or {}).get("sender") or {}
    cid = ci.get("contact_id") or meta_sender.get("id")
    return (int(cid) if cid else None), str(meta_sender.get("name") or "")


def parse(payload: dict[str, Any]) -> MessageEvent | ConversationEvent | None:
    event = payload.get("event")
    account = payload.get("account") or {}
    account_id = account.get("id")
    if event in ("message_created", "message_updated"):
        conv = payload.get("conversation") or {}
        if not account_id or not conv.get("id") or payload.get("id") is None:
            return None
        mtype = payload.get("message_type")
        if isinstance(mtype, int):  # một số phiên bản gửi số: 0 incoming, 1 outgoing, 2 activity, 3 template
            mtype = {0: "incoming", 1: "outgoing", 2: "activity", 3: "template"}.get(mtype, "activity")
        if mtype not in ("incoming", "outgoing", "template"):
            return None  # bỏ qua tin hệ thống (activity)
        sender = payload.get("sender") or {}
        stype = str(sender.get("type") or ("contact" if mtype == "incoming" else "user")).lower()
        if stype in ("agentbot", "agent_bot", "bot"):
            stype = "agent_bot"
        elif stype in ("user", "agent", "administrator"):
            stype = "user"
        elif stype != "contact":
            stype = "system"
        contact_id, contact_name = _contact_from_conv(conv)
        if mtype == "incoming" and stype == "contact" and sender.get("id"):
            contact_id = int(sender["id"])
            contact_name = str(sender.get("name") or contact_name)
        return MessageEvent(
            account_id=int(account_id),
            message_id=int(payload["id"]),
            conversation_id=int(conv["id"]),
            inbox_id=int(conv.get("inbox_id") or (payload.get("inbox") or {}).get("id") or 0) or None,
            contact_id=contact_id,
            contact_name=contact_name,
            direction="in" if mtype == "incoming" else "out",
            sender_type=stype,
            sender_id=int(sender["id"]) if sender.get("id") else None,
            private=bool(payload.get("private")),
            content=str(payload.get("content") or ""),
            attachments=[a for a in (payload.get("attachments") or []) if isinstance(a, dict)],
            created_at=_ts(payload.get("created_at")),
            conversation_status=conv.get("status"),
            raw_event=event,
        )
    if event and event.startswith("conversation_"):
        conv = payload
        if "conversation" in payload and isinstance(payload["conversation"], dict):
            conv = payload["conversation"]
        acc = account_id or (conv.get("account") or {}).get("id")
        if not acc or not conv.get("id"):
            return None
        contact_id, _ = _contact_from_conv(conv)
        return ConversationEvent(account_id=int(acc), conversation_id=int(conv["id"]), status=conv.get("status"),
                                 contact_id=contact_id, inbox_id=conv.get("inbox_id"), event=event)
    return None
