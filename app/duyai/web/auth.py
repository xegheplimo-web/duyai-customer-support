"""Đăng nhập bằng chính tài khoản Chatwoot (không tạo thêm mật khẩu), phiên làm việc và phân quyền.

- Đăng nhập email/mật khẩu Chatwoot, hoặc token truy cập cá nhân (Hồ sơ → Access Token).
- Đăng nhập một lần (SSO): nếu trình duyệt có cookie phiên của Chatwoot cùng tên miền, tự nhận diện.
- Quyền được kiểm tra ở backend cho từng yêu cầu: thành viên tài khoản, vai trò quản trị viên.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from itsdangerous import BadSignature, URLSafeSerializer
from sqlalchemy import text

from .. import redis_client, tenants
from ..chatwoot.client import ChatwootClient, ChatwootError
from ..config import get_settings
from ..db import row, system_conn
from ..security import decrypt, encrypt, random_token, safe_equals

log = logging.getLogger("duyai.auth")
COOKIE = "duyai_session"
REVERIFY_MINUTES = 10


def base_path() -> str:
    return urlparse(get_settings().public_url).path.rstrip("/")


def _signer() -> URLSafeSerializer:
    return URLSafeSerializer(get_settings().secret_key, salt="duyai-session")


def _accounts_from_profile(p: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for a in p.get("accounts") or []:
        if a.get("status", "active") not in ("active", None) and a.get("active_at") is None and a.get("status") == "suspended":
            continue
        out.append({"id": int(a["id"]), "name": a.get("name") or f"Tài khoản {a['id']}", "role": a.get("role") or "agent"})
    return out


def create_session(profile: dict[str, Any], user_token: str) -> dict[str, Any]:
    s = get_settings()
    sid = random_token(32)
    sess = {
        "id": sid, "chatwoot_user_id": int(profile["id"]), "email": (profile.get("email") or "").lower(),
        "name": profile.get("name") or profile.get("available_name") or "", "accounts": _accounts_from_profile(profile),
        "csrf": random_token(24), "expires_at": datetime.now(timezone.utc) + timedelta(hours=s.session_hours),
    }
    with system_conn() as c:
        c.execute(text("DELETE FROM login_sessions WHERE expires_at < now()"))
        c.execute(text("""INSERT INTO login_sessions(id, chatwoot_user_id, email, name, accounts, user_token_enc, csrf, expires_at)
                          VALUES (:id, :u, :e, :n, CAST(:a AS jsonb), :tok, :csrf, :exp)"""),
                  {"id": sid, "u": sess["chatwoot_user_id"], "e": sess["email"], "n": sess["name"],
                   "a": json.dumps(sess["accounts"], ensure_ascii=False), "tok": encrypt(user_token), "csrf": sess["csrf"],
                   "exp": sess["expires_at"]})
    return sess


def cookie_value(session_id: str) -> str:
    return _signer().dumps(session_id)


def set_cookie(response: Any, session_id: str) -> None:
    s = get_settings()
    samesite = "none" if (s.cookie_samesite.lower() == "none" and s.cookie_secure) else "lax"
    response.set_cookie(COOKIE, cookie_value(session_id), httponly=True, secure=s.cookie_secure, samesite=samesite,
                        max_age=s.session_hours * 3600, path=base_path() or "/")


def destroy_session(session_id: str) -> None:
    with system_conn() as c:
        c.execute(text("DELETE FROM login_sessions WHERE id = :i"), {"i": session_id})


def login_with_password(email: str, password: str, ip: str) -> dict[str, Any]:
    if redis_client.rate_hit(f"login:{ip}:{email.lower()}", 900) > 10:
        raise HTTPException(429, "Bạn thử đăng nhập quá nhiều lần. Vui lòng đợi 15 phút.")
    try:
        data = ChatwootClient.sign_in(email, password)
        token = data["access_token"]
        with ChatwootClient(token=token) as c:
            profile = c.profile()
    except ChatwootError as e:
        raise HTTPException(401 if e.status in (401, None) else 502, str(e)) from e
    return create_session(profile, token)


def login_with_token(token: str, ip: str) -> dict[str, Any]:
    if redis_client.rate_hit(f"login-token:{ip}", 900) > 20:
        raise HTTPException(429, "Thử quá nhiều lần. Vui lòng đợi 15 phút.")
    try:
        with ChatwootClient(token=token.strip()) as c:
            profile = c.profile()
    except ChatwootError as e:
        raise HTTPException(401, "Token không hợp lệ") from e
    return create_session(profile, token.strip())


def login_with_chatwoot_cookie(cookie: str) -> dict[str, Any] | None:
    headers = ChatwootClient.session_headers_from_cookie(cookie)
    if not headers:
        return None
    try:
        with ChatwootClient(session_headers=headers) as c:
            profile = c.profile()
    except ChatwootError:
        return None
    token = profile.get("access_token")
    if not token:
        return None
    return create_session(profile, token)


def _load(session_id: str) -> dict[str, Any] | None:
    with system_conn() as c:
        return row(c, "SELECT * FROM login_sessions WHERE id = :i AND expires_at > now()", i=session_id)


def _reverify(sess: dict[str, Any]) -> dict[str, Any] | None:
    """Định kỳ hỏi lại Chatwoot: người dùng bị xóa/khóa hoặc đổi quyền thì phiên cập nhật theo."""
    token = decrypt(sess["user_token_enc"])
    if not token:
        return None
    try:
        with ChatwootClient(token=token) as c:
            profile = c.profile()
    except ChatwootError as e:
        if e.status in (401, 403, 404):
            destroy_session(sess["id"])
            return None
        return sess  # Chatwoot tạm thời không phản hồi: giữ phiên
    accounts = _accounts_from_profile(profile)
    with system_conn() as c:
        c.execute(text("UPDATE login_sessions SET accounts = CAST(:a AS jsonb), last_verified_at = now() WHERE id = :i"),
                  {"a": json.dumps(accounts, ensure_ascii=False), "i": sess["id"]})
    sess["accounts"] = accounts
    return sess


def current_session(request: Request) -> dict[str, Any] | None:
    raw = request.cookies.get(COOKIE)
    if not raw:
        return None
    try:
        sid = _signer().loads(raw)
    except BadSignature:
        return None
    sess = _load(sid)
    if not sess:
        return None
    if datetime.now(timezone.utc) - sess["last_verified_at"] > timedelta(minutes=REVERIFY_MINUTES):
        sess = _reverify(sess)
    return sess


def require_session(request: Request) -> dict[str, Any]:
    sess = current_session(request)
    if not sess:
        raise HTTPException(401, "Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.")
    if request.method not in ("GET", "HEAD", "OPTIONS"):
        if not safe_equals(request.headers.get("x-csrf-token"), sess["csrf"]):
            raise HTTPException(403, "Yêu cầu không hợp lệ (CSRF). Hãy tải lại trang.")
    return sess


def is_super_admin(sess: dict[str, Any]) -> bool:
    return sess.get("email", "").lower() in get_settings().super_admins


class AccountCtx:
    def __init__(self, sess: dict[str, Any], account: dict[str, Any], tenant: dict[str, Any] | None):
        self.sess = sess
        self.account = account
        self.tenant = tenant
        self.is_admin = account.get("role") == "administrator"
        self.actor = f"{sess.get('email')}"

    @property
    def user_token(self) -> str:
        tok = decrypt(self.sess["user_token_enc"])
        if not tok:
            raise HTTPException(401, "Phiên đăng nhập không hợp lệ")
        return tok

    def need_tenant(self) -> dict[str, Any]:
        if not self.tenant:
            raise HTTPException(409, "Tài khoản chưa được kết nối AI. Hãy hoàn thành bước Kết nối.")
        return self.tenant

    def need_admin(self) -> None:
        if not self.is_admin:
            raise HTTPException(403, "Chỉ Quản trị viên của tài khoản mới thực hiện được thao tác này.")


def account_ctx(account_id: int, sess: dict[str, Any] = Depends(require_session)) -> AccountCtx:
    acc = next((a for a in sess.get("accounts") or [] if int(a["id"]) == int(account_id)), None)
    if not acc:
        raise HTTPException(403, "Bạn không thuộc tài khoản này")
    return AccountCtx(sess, acc, tenants.get_by_account(int(account_id)))
