"""Trang giao diện, đăng nhập, webhook và kiểm tra sức khỏe."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import __version__, redis_client
from ..ai import inbound
from ..config import get_settings
from ..db import scalar, system_conn
from .auth import COOKIE, base_path, current_session, destroy_session, login_with_chatwoot_cookie, login_with_password, \
    login_with_token, set_cookie, _signer

log = logging.getLogger("duyai.web")
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))
router = APIRouter()

PAGES = {
    "setup": "Thiết lập",
    "knowledge": "Kho kiến thức AI",
    "settings": "Cài đặt AI",
    "contacts": "Cài đặt AI riêng theo liên hệ",
    "playground": "Kiểm thử AI",
    "logs": "Nhật ký & chất lượng",
    "plan": "Gói sử dụng",
}


def _ctx(request: Request, **extra: Any) -> dict[str, Any]:
    s = get_settings()
    return {"request": request, "BASE": base_path(), "version": __version__, "chatwoot_url": s.chatwoot_public_url.rstrip("/"),
            **extra}


# ------------------------------------------------------------------ đăng nhập
@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request, next: str = "") -> HTMLResponse:
    sess = current_session(request)
    if sess:
        return RedirectResponse(f"{base_path()}/", status_code=303)  # type: ignore[return-value]
    cw_cookie = request.cookies.get("cw_d_session_info")
    if cw_cookie:
        new = login_with_chatwoot_cookie(cw_cookie)
        if new:
            resp = RedirectResponse(_safe_next(next), status_code=303)
            set_cookie(resp, new["id"])
            return resp  # type: ignore[return-value]
    return templates.TemplateResponse(request, "login.html", _ctx(request, next=next, error=None))


def _safe_next(nxt: str) -> str:
    b = base_path()
    if nxt and nxt.startswith(f"{b}/") and not nxt.startswith("//"):
        return nxt
    return f"{b}/"


@router.post("/login", response_class=HTMLResponse)
def login_submit(request: Request, email: str = Form(""), password: str = Form(""), token: str = Form(""),
                 next: str = Form("")) -> HTMLResponse:
    ip = request.client.host if request.client else "?"
    try:
        sess = login_with_token(token, ip) if token.strip() else login_with_password(email.strip(), password, ip)
    except HTTPException as e:
        return templates.TemplateResponse(request, "login.html", _ctx(request, next=next, error=e.detail), status_code=e.status_code)
    resp = RedirectResponse(_safe_next(next), status_code=303)
    set_cookie(resp, sess["id"])
    return resp  # type: ignore[return-value]


@router.get("/logout")
def logout(request: Request) -> RedirectResponse:
    raw = request.cookies.get(COOKIE)
    if raw:
        try:
            destroy_session(_signer().loads(raw))
        except Exception:  # noqa: BLE001
            pass
    resp = RedirectResponse(f"{base_path()}/login", status_code=303)
    resp.delete_cookie(COOKIE, path=base_path() or "/")
    return resp


@router.get("/api/sso")
def sso(request: Request) -> JSONResponse:
    """Tab Trợ lý AI trong Chatwoot gọi để tự đăng nhập bằng phiên Chatwoot (nếu cùng tên miền)."""
    sess = current_session(request)
    if sess:
        return JSONResponse({"ok": True, "csrf": sess["csrf"], "accounts": sess["accounts"]})
    cw_cookie = request.cookies.get("cw_d_session_info")
    if cw_cookie:
        new = login_with_chatwoot_cookie(cw_cookie)
        if new:
            resp = JSONResponse({"ok": True, "csrf": new["csrf"], "accounts": new["accounts"]})
            set_cookie(resp, new["id"])
            return resp
    return JSONResponse({"ok": False}, status_code=401)


# ------------------------------------------------------------------ trang
def _require_page_session(request: Request) -> dict[str, Any] | RedirectResponse:
    sess = current_session(request)
    if not sess:
        return RedirectResponse(f"{base_path()}/login?next={request.url.path}", status_code=303)
    return sess


@router.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    sess = _require_page_session(request)
    if isinstance(sess, RedirectResponse):
        return sess  # type: ignore[return-value]
    accounts = sess["accounts"]
    if len(accounts) == 1:
        return RedirectResponse(f"{base_path()}/a/{accounts[0]['id']}/setup", status_code=303)  # type: ignore[return-value]
    return templates.TemplateResponse(request, "accounts.html", _ctx(request, sess=sess, accounts=accounts, page="accounts"))


@router.get("/a/{account_id}/{page}", response_class=HTMLResponse)
def page(request: Request, account_id: int, page: str) -> HTMLResponse:
    sess = _require_page_session(request)
    if isinstance(sess, RedirectResponse):
        return sess  # type: ignore[return-value]
    if page not in PAGES:
        raise HTTPException(404, "Không có trang này")
    acc = next((a for a in sess["accounts"] if int(a["id"]) == account_id), None)
    if not acc:
        raise HTTPException(403, "Bạn không thuộc tài khoản này")
    return templates.TemplateResponse(request, f"{page}.html", _ctx(
        request, sess=sess, account=acc, accounts=sess["accounts"], page=page, title=PAGES[page], pages=PAGES,
        csrf=sess["csrf"], is_admin=acc.get("role") == "administrator"))


@router.get("/panel", response_class=HTMLResponse)
def panel(request: Request) -> HTMLResponse:
    """Tab "Trợ lý AI" hiển thị bên trong cửa sổ hội thoại Chatwoot (Dashboard App)."""
    return templates.TemplateResponse(request, "panel.html", _ctx(request))


# ------------------------------------------------------------------ webhook
@router.post("/webhooks/chatwoot/{token}")
async def webhook(token: str, request: Request) -> JSONResponse:
    raw = await request.body()
    if len(raw) > 2_000_000:
        return JSONResponse({"error": "too large"}, status_code=413)
    try:
        result = inbound.handle(token, raw, {k.lower(): v for k, v in request.headers.items()})
    except inbound.WebhookRejected as e:
        return JSONResponse({"error": str(e)}, status_code=e.status)
    return JSONResponse(result)


# ------------------------------------------------------------------ sức khỏe
@router.get("/healthz")
def healthz() -> JSONResponse:
    checks: dict[str, Any] = {"version": __version__}
    ok = True
    try:
        with system_conn() as c:
            checks["db"] = bool(scalar(c, "SELECT 1"))
            checks["jobs_queued"] = int(scalar(c, "SELECT count(*) FROM jobs WHERE status = 'queued'") or 0)
            checks["jobs_failed_24h"] = int(scalar(c, "SELECT count(*) FROM jobs WHERE status = 'failed' AND updated_at > now() - interval '1 day'") or 0)
    except Exception as e:  # noqa: BLE001
        ok, checks["db"] = False, f"lỗi: {e}"
    try:
        checks["redis"] = bool(redis_client.get_redis().ping())
    except Exception as e:  # noqa: BLE001
        ok, checks["redis"] = False, f"lỗi: {e}"
    return JSONResponse({"ok": ok, **checks}, status_code=200 if ok else 503)
