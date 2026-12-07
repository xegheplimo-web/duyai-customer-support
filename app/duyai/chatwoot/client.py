"""Gọi API Chatwoot (Application API). Không sửa mã nguồn Chatwoot – chỉ dùng API công khai.

Hai loại token:
- Token người dùng (quản trị viên) – dùng khi thiết lập: tạo Agent Bot, gắn bot vào kênh, tạo Dashboard App.
- Token của Agent Bot – dùng khi vận hành: gửi tin nhắn, ghi chú nội bộ, đổi trạng thái hội thoại.
"""
from __future__ import annotations

import json
from typing import Any
from urllib.parse import unquote, urlparse

import httpx

from ..config import get_settings, normalize_hostname


class ChatwootError(RuntimeError):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


_transport: httpx.BaseTransport | None = None


def set_transport(t: httpx.BaseTransport | None) -> None:
    """Kiểm thử: chuyển mọi lời gọi tới máy chủ Chatwoot giả lập."""
    global _transport
    _transport = t


def _effective_port(u: Any) -> int | None:
    port = u.port
    if port is not None:
        return port
    return {"http": 80, "https": 443}.get(u.scheme.lower())


def to_internal(url: str) -> str:
    """Đổi URL công khai của Chatwoot (vd. http://localhost:3000) sang URL nội bộ trong Docker (http://rails:3000)."""
    s = get_settings()
    try:
        u = urlparse(url)
        pub = urlparse(s.chatwoot_public_url)
        u_port = _effective_port(u)
        pub_port = _effective_port(pub)
    except ValueError:
        return url
    if (not u.hostname or not pub.hostname or u.scheme.lower() != pub.scheme.lower()
            or normalize_hostname(u.hostname) != normalize_hostname(pub.hostname) or u_port != pub_port
            or u.username is not None or u.password is not None):
        return url
    pub_path = pub.path.rstrip("/")
    if pub_path:
        if u.path != pub_path and not u.path.startswith(pub_path + "/"):
            return url
        rest = u.path[len(pub_path):]
    else:
        rest = u.path
    suffix = rest
    if u.query:
        suffix += f"?{u.query}"
    if u.fragment:
        suffix += f"#{u.fragment}"
    return s.chatwoot_internal_url.rstrip("/") + suffix


def _validate_attachment_url(url: str) -> None:
    message = "URL tệp đính kèm không hợp lệ hoặc không được phép"
    try:
        u = urlparse(url)
        _ = u.port
    except ValueError as e:
        raise ChatwootError(message) from e
    if u.scheme.lower() not in ("http", "https"):
        raise ChatwootError(message)
    if u.username is not None or u.password is not None or not u.hostname or "#" in url:
        raise ChatwootError(message)
    if normalize_hostname(u.hostname) not in get_settings().attachment_allowed_host_set:
        raise ChatwootError(message)


class ChatwootClient:
    def __init__(self, token: str | None = None, session_headers: dict[str, str] | None = None,
                 base_url: str | None = None, timeout: float = 20.0):
        self.base_url = (base_url or get_settings().chatwoot_internal_url).rstrip("/")
        headers = {"Accept": "application/json"}
        if token:
            headers["api_access_token"] = token
        if session_headers:
            headers.update(session_headers)
        self._client = httpx.Client(base_url=self.base_url, headers=headers, timeout=timeout,
                                    transport=_transport, follow_redirects=False)

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "ChatwootClient":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()

    # ------------------------------------------------------------------ cơ bản
    def _req(self, method: str, path: str, **kw: Any) -> Any:
        try:
            r = self._client.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise ChatwootError(f"Không kết nối được Chatwoot ({self.base_url}): {e}") from e
        if r.status_code == 401:
            raise ChatwootError("Chatwoot từ chối: token không hợp lệ hoặc đã hết hạn", 401)
        if r.status_code == 403:
            raise ChatwootError("Chatwoot từ chối: tài khoản không đủ quyền (cần quyền Quản trị viên)", 403)
        if r.status_code == 404:
            raise ChatwootError(f"Chatwoot không tìm thấy {path}", 404)
        if r.status_code >= 400:
            raise ChatwootError(f"Chatwoot lỗi {r.status_code}: {r.text[:300]}", r.status_code)
        if not r.content:
            return {}
        try:
            return r.json()
        except json.JSONDecodeError:
            return {"raw": r.text}

    @staticmethod
    def _payload(data: Any) -> Any:
        if isinstance(data, dict) and "payload" in data:
            return data["payload"]
        return data

    # ------------------------------------------------------------------ xác thực
    @classmethod
    def sign_in(cls, email: str, password: str) -> dict[str, Any]:
        c = cls()
        try:
            r = c._client.post("/auth/sign_in", json={"email": email, "password": password})
        except httpx.HTTPError as e:
            raise ChatwootError(f"Không kết nối được Chatwoot: {e}") from e
        finally:
            pass
        if r.status_code in (401, 422):
            c.close()
            raise ChatwootError("Email hoặc mật khẩu không đúng", 401)
        if r.status_code >= 400:
            c.close()
            raise ChatwootError(f"Chatwoot lỗi {r.status_code}", r.status_code)
        data = r.json().get("data") or {}
        c.close()
        if not data.get("access_token"):
            raise ChatwootError("Chatwoot không trả về access token (tài khoản có bật xác thực 2 lớp?)")
        return data

    def profile(self) -> dict[str, Any]:
        return self._req("GET", "/api/v1/profile")

    @staticmethod
    def session_headers_from_cookie(cookie_value: str) -> dict[str, str] | None:
        """Đọc cookie cw_d_session_info của giao diện Chatwoot (đăng nhập một lần)."""
        try:
            info = json.loads(unquote(cookie_value))
        except (json.JSONDecodeError, TypeError):
            return None
        keys = ("access-token", "client", "uid")
        if not all(info.get(k) for k in keys):
            return None
        h = {k: str(info[k]) for k in keys}
        h["token-type"] = str(info.get("token-type") or "Bearer")
        return h

    # ------------------------------------------------------------------ thiết lập (token quản trị viên)
    def list_inboxes(self, account_id: int) -> list[dict[str, Any]]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/inboxes")) or []

    def create_web_inbox(self, account_id: int, name: str, website_url: str) -> dict[str, Any]:
        body = {"name": name, "channel": {"type": "web_widget", "website_url": website_url,
                                          "welcome_title": "Xin chào!", "widget_color": "#1f6feb"}}
        return self._req("POST", f"/api/v1/accounts/{account_id}/inboxes", json=body)

    def list_agent_bots(self, account_id: int) -> list[dict[str, Any]]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/agent_bots")) or []

    def create_agent_bot(self, account_id: int, name: str, outgoing_url: str, description: str = "") -> dict[str, Any]:
        return self._req("POST", f"/api/v1/accounts/{account_id}/agent_bots",
                         json={"name": name, "description": description, "outgoing_url": outgoing_url})

    def update_agent_bot(self, account_id: int, bot_id: int, **fields: Any) -> dict[str, Any]:
        return self._req("PATCH", f"/api/v1/accounts/{account_id}/agent_bots/{bot_id}", json=fields)

    def get_agent_bot(self, account_id: int, bot_id: int) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/accounts/{account_id}/agent_bots/{bot_id}")

    def delete_agent_bot(self, account_id: int, bot_id: int) -> None:
        self._req("DELETE", f"/api/v1/accounts/{account_id}/agent_bots/{bot_id}")

    def reset_bot_token(self, account_id: int, bot_id: int) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/accounts/{account_id}/agent_bots/{bot_id}/reset_access_token")

    def set_inbox_bot(self, account_id: int, inbox_id: int, bot_id: int | None) -> None:
        self._req("POST", f"/api/v1/accounts/{account_id}/inboxes/{inbox_id}/set_agent_bot", json={"agent_bot": bot_id})

    def get_inbox_bot(self, account_id: int, inbox_id: int) -> dict[str, Any] | None:
        try:
            data = self._req("GET", f"/api/v1/accounts/{account_id}/inboxes/{inbox_id}/agent_bot")
        except ChatwootError as e:
            if e.status == 404:
                return None
            raise
        if not isinstance(data, dict):
            return None
        bot = data.get("agent_bot")
        return bot if isinstance(bot, dict) and bot else None

    def list_dashboard_apps(self, account_id: int) -> list[dict[str, Any]]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/dashboard_apps")) or []

    def create_dashboard_app(self, account_id: int, title: str, url: str) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/accounts/{account_id}/dashboard_apps",
                         json={"title": title, "content": [{"type": "frame", "url": url}]})

    def delete_dashboard_app(self, account_id: int, app_id: int) -> None:
        self._req("DELETE", f"/api/v1/accounts/{account_id}/dashboard_apps/{app_id}")

    def get_contact(self, account_id: int, contact_id: int) -> dict[str, Any]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/contacts/{contact_id}"))

    def get_conversation(self, account_id: int, conversation_id: int) -> dict[str, Any]:
        return self._req("GET", f"/api/v1/accounts/{account_id}/conversations/{conversation_id}")

    def list_contacts(self, account_id: int, page: int = 1) -> list[dict[str, Any]]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/contacts", params={"page": page})) or []

    def search_contacts(self, account_id: int, q: str) -> list[dict[str, Any]]:
        return self._payload(self._req("GET", f"/api/v1/accounts/{account_id}/contacts/search", params={"q": q})) or []

    # ------------------------------------------------------------------ vận hành (token Agent Bot)
    def send_message(self, account_id: int, conversation_id: int, content: str, private: bool = False) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/accounts/{account_id}/conversations/{conversation_id}/messages",
                         json={"content": content, "message_type": "outgoing", "private": private})

    def toggle_status(self, account_id: int, conversation_id: int, status: str) -> dict[str, Any]:
        return self._req("POST", f"/api/v1/accounts/{account_id}/conversations/{conversation_id}/toggle_status",
                         json={"status": status})

    def toggle_typing(self, account_id: int, conversation_id: int, on: bool) -> None:
        try:
            self._req("POST", f"/api/v1/accounts/{account_id}/conversations/{conversation_id}/toggle_typing_status",
                      json={"typing_status": "on" if on else "off"})
        except ChatwootError:
            pass  # không quan trọng

    def download(self, url: str, max_bytes: int) -> bytes:
        """Tải tệp đính kèm (URL ActiveStorage có chữ ký). Giới hạn dung lượng."""
        _validate_attachment_url(url)
        target = to_internal(url)
        _validate_attachment_url(target)
        try:
            with httpx.Client(timeout=30, transport=_transport, follow_redirects=False) as c:
                with c.stream("GET", target) as r:
                    if 300 <= r.status_code < 400 or r.status_code >= 400:
                        raise ChatwootError(f"Không tải được tệp đính kèm ({r.status_code})", r.status_code)
                    buf = bytearray()
                    for chunk in r.iter_bytes():
                        buf.extend(chunk)
                        if len(buf) > max_bytes:
                            raise ChatwootError("Tệp đính kèm vượt quá dung lượng cho phép")
                    return bytes(buf)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise ChatwootError(f"Lỗi tải tệp: {e}") from e
