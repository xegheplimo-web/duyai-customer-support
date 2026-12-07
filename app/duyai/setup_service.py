"""Tự thiết lập (onboarding): kết nối Chatwoot, chọn kênh, kích hoạt AI – người dùng chỉ bấm nút.

Hệ thống tự tạo Agent Bot (nhận tin nhắn), Dashboard App (tab "Trợ lý AI" trong cửa sổ hội thoại),
gắn bot vào các kênh được chọn. Không cần hiểu API, webhook hay token.
"""
from __future__ import annotations

from typing import Any

from . import tenants
from .billing import usage
from .chatwoot.client import ChatwootClient, ChatwootError
from .config import get_settings
from .db import scalar, tenant_conn
from .security import random_token

BOT_NAME = "Trợ lý AI DuyAI"
PANEL_TITLE = "Trợ lý AI"


def webhook_url(tenant: dict[str, Any]) -> str:
    return f"{get_settings().webhook_base_url.rstrip('/')}/webhooks/chatwoot/{tenant['webhook_token']}"


def panel_url() -> str:
    return f"{get_settings().public_url.rstrip('/')}/panel"


def connect(account: dict[str, Any], user_token: str, actor: str) -> dict[str, Any]:
    tenant = tenants.ensure(int(account["id"]), account.get("name") or "")
    url = webhook_url(tenant)
    with ChatwootClient(token=user_token) as cw:
        bot = None
        if tenant.get("agent_bot_id"):
            try:
                bot = cw.get_agent_bot(account["id"], tenant["agent_bot_id"])
            except ChatwootError as e:
                if e.status != 404:
                    raise
        if bot is None:
            for b in cw.list_agent_bots(account["id"]):
                if "/webhooks/chatwoot/" in str(b.get("outgoing_url") or "") and b.get("account_id") == account["id"]:
                    bot = b
                    break
        if bot is None:
            bot = cw.create_agent_bot(account["id"], BOT_NAME, url, "Trả lời khách bằng AI dựa trên Kho kiến thức (DuyAI)")
        elif bot.get("outgoing_url") != url:
            bot = {**bot, **cw.update_agent_bot(account["id"], bot["id"], outgoing_url=url)}
        token = bot.get("access_token")
        if not token:
            token = (cw.reset_bot_token(account["id"], bot["id"]) or {}).get("access_token")
        if not token:
            raise ChatwootError("Chatwoot không cấp token cho Agent Bot. Hãy kiểm tra phiên bản Chatwoot.")
        tenants.update(tenant["id"], agent_bot_id=int(bot["id"]))
        tenants.set_bot_token(tenant["id"], token)
        if bot.get("secret"):
            tenants.set_webhook_secret(tenant["id"], bot["secret"])

        app_id = None
        for a in cw.list_dashboard_apps(account["id"]):
            content = a.get("content") or []
            if any(str(x.get("url", "")).startswith(panel_url()) for x in content if isinstance(x, dict)):
                app_id = a["id"]
                break
        if app_id is None:
            app_id = cw.create_dashboard_app(account["id"], PANEL_TITLE, panel_url()).get("id")
        tenants.update(tenant["id"], dashboard_app_id=app_id)
    tenants.audit(tenant["id"], actor, "setup.connect", {"bot_id": bot.get("id"), "dashboard_app_id": app_id})
    return status(account, user_token)


def status(account: dict[str, Any], user_token: str) -> dict[str, Any]:
    tenant = tenants.get_by_account(int(account["id"]))
    out: dict[str, Any] = {"connected": False, "inboxes": [], "kb_ready": 0, "config_saved": False, "tested": False,
                           "active": False, "errors": [], "tenant_status": tenant["status"] if tenant else None}
    try:
        with ChatwootClient(token=user_token) as cw:
            inboxes = cw.list_inboxes(account["id"])
            bot_ok = False
            if tenant and tenant.get("agent_bot_id"):
                try:
                    cw.get_agent_bot(account["id"], tenant["agent_bot_id"])
                    bot_ok = True
                except ChatwootError as e:
                    out["errors"].append("Không tìm thấy Agent Bot trên Chatwoot – hãy bấm Kết nối lại" if e.status == 404 else str(e))
            for ib in inboxes:
                attached = None
                if tenant and tenant.get("agent_bot_id"):
                    try:
                        b = cw.get_inbox_bot(account["id"], ib["id"])
                        attached = (b or {}).get("id")
                    except ChatwootError:
                        attached = None
                out["inboxes"].append({"id": ib["id"], "name": ib.get("name"), "channel_type": ib.get("channel_type"),
                                       "website_token": ib.get("website_token"),
                                       "ai": bool(tenant and attached == tenant.get("agent_bot_id")),
                                       "other_bot": bool(attached and tenant and attached != tenant.get("agent_bot_id"))})
    except ChatwootError as e:
        out["errors"].append(f"Không kết nối được Chatwoot: {e}")
        bot_ok = False
    if tenant:
        out["connected"] = bot_ok and bool(tenant.get("bot_token_enc"))
        out["active"] = tenant["status"] == "active"
        with tenant_conn(tenant["id"]) as c:
            out["kb_ready"] = int(scalar(c, "SELECT count(*) FROM documents WHERE tenant_id = :t AND status = 'ready'", t=tenant["id"]) or 0)
            out["config_saved"] = int(scalar(c, "SELECT count(*) FROM ai_settings_history WHERE tenant_id = :t", t=tenant["id"]) or 0) > 0
            out["tested"] = int(scalar(c, "SELECT count(*) FROM audit_logs WHERE tenant_id = :t AND action = 'playground.run'", t=tenant["id"]) or 0) > 0
        out["default_mode"] = tenants.get_config(tenant["id"]).get("default_mode")
        out["auto_paused_reason"] = tenant.get("auto_paused_reason")
        out["panel_url"] = panel_url()
    return out


def backfill_webhook_secret(account: dict[str, Any], user_token: str, tenant: dict[str, Any], actor: str) -> None:
    """Nạp secret ký webhook từ Agent Bot hiện có cho tenant được tạo trước khi có trường này."""
    if not tenant.get("agent_bot_id"):
        raise ChatwootError("Chưa có Agent Bot để nạp secret. Hãy bấm Kết nối trước.")
    with ChatwootClient(token=user_token) as cw:
        bot = cw.get_agent_bot(account["id"], int(tenant["agent_bot_id"]))
    secret = bot.get("secret")
    if not secret:
        raise ChatwootError("Chatwoot không trả về secret ký webhook cho Agent Bot. Hãy nâng cấp Chatwoot hoặc kết nối lại.")
    tenants.set_webhook_secret(tenant["id"], secret)
    tenants.audit(tenant["id"], actor, "setup.backfill_webhook_secret", {"bot_id": bot.get("id")})


def set_inboxes(account: dict[str, Any], user_token: str, inbox_ids: list[int], actor: str, force: bool = False) -> dict[str, Any]:
    tenant = tenants.get_by_account(int(account["id"]))
    if not tenant or not tenant.get("agent_bot_id"):
        raise ChatwootError("Chưa kết nối. Hãy bấm Kết nối trước.")
    limit = (usage.plan_of(tenant).get("limits") or {}).get("channels")
    if limit and len(inbox_ids) > int(limit):
        raise ChatwootError(f"Gói hiện tại cho phép tối đa {limit} kênh")
    wanted = {int(i) for i in inbox_ids}
    attached: list[int] = []
    skipped: list[dict[str, Any]] = []
    with ChatwootClient(token=user_token) as cw:
        for ib in cw.list_inboxes(account["id"]):
            iid = int(ib["id"])
            current = (cw.get_inbox_bot(account["id"], iid) or {}).get("id")
            if iid in wanted:
                if current and current != tenant["agent_bot_id"] and not force:
                    skipped.append({"id": iid, "name": ib.get("name"), "reason": "Kênh đang dùng bot khác"})
                    continue
                if current != tenant["agent_bot_id"]:
                    cw.set_inbox_bot(account["id"], iid, tenant["agent_bot_id"])
                attached.append(iid)
            elif current == tenant["agent_bot_id"]:
                cw.set_inbox_bot(account["id"], iid, None)
    tenants.update(tenant["id"], inbox_ids=attached)
    tenants.audit(tenant["id"], actor, "setup.inboxes", {"attached": attached, "skipped": skipped})
    return {"attached": attached, "skipped": skipped}


def create_web_inbox(account: dict[str, Any], user_token: str, name: str, website_url: str, actor: str) -> dict[str, Any]:
    with ChatwootClient(token=user_token) as cw:
        ib = cw.create_web_inbox(account["id"], name or "Website", website_url)
    t = tenants.get_by_account(int(account["id"]))
    if t:
        tenants.audit(t["id"], actor, "setup.web_inbox", {"inbox_id": ib.get("id")})
    return {"id": ib.get("id"), "name": ib.get("name"), "script": ib.get("web_widget_script"),
            "website_token": ib.get("website_token")}


def activate(tenant: dict[str, Any], mode: str, actor: str) -> None:
    cfg = tenants.get_config(tenant["id"])
    if mode in ("off", "suggest", "approve", "auto"):
        cfg["default_mode"] = mode
        tenants.save_config(tenant["id"], cfg, actor)
    tenants.update(tenant["id"], status="active")
    tenants.audit(tenant["id"], actor, "setup.activate", {"mode": mode})


def deactivate(account: dict[str, Any], user_token: str | None, tenant: dict[str, Any], actor: str, detach: bool = False) -> None:
    tenants.update(tenant["id"], status="setup")
    if detach and user_token and tenant.get("agent_bot_id"):
        with ChatwootClient(token=user_token) as cw:
            for iid in tenant.get("inbox_ids") or []:
                try:
                    cw.set_inbox_bot(account["id"], int(iid), None)
                except ChatwootError:
                    pass
        tenants.update(tenant["id"], inbox_ids=[])
    tenants.audit(tenant["id"], actor, "setup.deactivate", {"detach": detach})


def rotate_webhook(account: dict[str, Any], user_token: str, tenant: dict[str, Any], actor: str) -> None:
    """Đổi đường dẫn nhận sự kiện (khi nghi lộ). Tự cập nhật lại Agent Bot."""
    tenants.update(tenant["id"], webhook_token=random_token(32))
    t = tenants.get(tenant["id"])
    assert t
    with ChatwootClient(token=user_token) as cw:
        cw.update_agent_bot(account["id"], t["agent_bot_id"], outgoing_url=webhook_url(t))
    tenants.audit(tenant["id"], actor, "setup.rotate_webhook", {})
