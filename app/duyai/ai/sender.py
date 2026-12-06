"""Kênh gửi tin. Chế độ kiểm thử dùng NullSender – tuyệt đối không gọi Chatwoot."""
from __future__ import annotations

from typing import Any, Protocol

from .. import tenants
from ..chatwoot.client import ChatwootClient, ChatwootError


class Sender(Protocol):
    is_real: bool

    def reply(self, conversation_id: int, content: str) -> int | None: ...
    def note(self, conversation_id: int, content: str) -> int | None: ...
    def open_for_human(self, conversation_id: int) -> None: ...


class ChatwootSender:
    is_real = True

    def __init__(self, tenant: dict[str, Any]):
        token = tenants.bot_token(tenant)
        if not token:
            raise ChatwootError("Tài khoản chưa có token Agent Bot – hãy chạy lại bước kết nối")
        self.account_id = tenant["chatwoot_account_id"]
        self.client = ChatwootClient(token=token)

    def reply(self, conversation_id: int, content: str) -> int | None:
        r = self.client.send_message(self.account_id, conversation_id, content, private=False)
        return r.get("id")

    def note(self, conversation_id: int, content: str) -> int | None:
        r = self.client.send_message(self.account_id, conversation_id, content, private=True)
        return r.get("id")

    def open_for_human(self, conversation_id: int) -> None:
        self.client.toggle_status(self.account_id, conversation_id, "open")


class NullSender:
    """Dùng cho Khu vực kiểm thử: ghi lại hành động nhưng không gửi đi đâu cả."""
    is_real = False

    def __init__(self) -> None:
        self.actions: list[dict[str, Any]] = []

    def reply(self, conversation_id: int, content: str) -> int | None:
        self.actions.append({"type": "reply", "content": content})
        return None

    def note(self, conversation_id: int, content: str) -> int | None:
        self.actions.append({"type": "note", "content": content})
        return None

    def open_for_human(self, conversation_id: int) -> None:
        self.actions.append({"type": "handoff"})
