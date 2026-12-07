"""Tài khoản (tenant) = một tài khoản Chatwoot. Lưu thông tin tích hợp, cấu hình AI và nhật ký thao tác."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text

from .ai.config_schema import default_config, validate_config
from .db import row, rows, system_conn, tenant_conn
from .security import decrypt, encrypt, random_token


def get(tenant_id: int) -> dict[str, Any] | None:
    with system_conn() as c:
        return row(c, "SELECT * FROM tenants WHERE id = :i", i=tenant_id)


def get_by_account(account_id: int) -> dict[str, Any] | None:
    with system_conn() as c:
        return row(c, "SELECT * FROM tenants WHERE chatwoot_account_id = :a", a=account_id)


def get_by_webhook_token(token: str) -> dict[str, Any] | None:
    if not token or len(token) < 16:
        return None
    with system_conn() as c:
        return row(c, "SELECT * FROM tenants WHERE webhook_token = :t AND status <> 'deleted'", t=token)


def ensure(account_id: int, name: str = "", template: str = "support") -> dict[str, Any]:
    t = get_by_account(account_id)
    if t:
        if t["status"] == "deleted":
            with system_conn() as c:
                c.execute(text("UPDATE tenants SET status = 'setup', webhook_token = :w, updated_at = now() WHERE id = :i"),
                          {"w": random_token(32), "i": t["id"]})
            t = get(t["id"])
        return t  # type: ignore[return-value]
    with system_conn() as c:
        t = row(c, """INSERT INTO tenants(chatwoot_account_id, name, webhook_token) VALUES (:a, :n, :w)
                      ON CONFLICT (chatwoot_account_id) DO UPDATE SET name = EXCLUDED.name RETURNING *""",
                a=account_id, n=name, w=random_token(32))
    assert t
    with tenant_conn(t["id"]) as c:
        c.execute(text("INSERT INTO ai_settings(tenant_id, config) VALUES (:t, CAST(:c AS jsonb)) ON CONFLICT DO NOTHING"),
                  {"t": t["id"], "c": json.dumps(default_config(template), ensure_ascii=False)})
    return t


def update(tenant_id: int, **fields: Any) -> None:
    allowed = {"name", "status", "agent_bot_id", "bot_token_enc", "dashboard_app_id", "plan_code",
               "provider_key_enc", "auto_paused_reason", "auto_paused_at", "webhook_token", "inbox_ids",
               "webhook_secret_enc"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if not sets:
        return
    for k, v in list(sets.items()):
        if isinstance(v, (list, dict)):
            sets[k] = json.dumps(v)
    clause = ", ".join(f"{k} = CAST(:{k} AS jsonb)" if k == "inbox_ids" else f"{k} = :{k}" for k in sets)
    with system_conn() as c:
        c.execute(text(f"UPDATE tenants SET {clause}, updated_at = now() WHERE id = :_id"), {**sets, "_id": tenant_id})


def set_bot_token(tenant_id: int, token: str | None) -> None:
    update(tenant_id, bot_token_enc=encrypt(token) if token else None)


def bot_token(tenant: dict[str, Any]) -> str | None:
    return decrypt(tenant.get("bot_token_enc"))


def set_webhook_secret(tenant_id: int, secret: str | None) -> None:
    update(tenant_id, webhook_secret_enc=encrypt(secret) if secret else None)


def webhook_secret(tenant: dict[str, Any]) -> str | None:
    return decrypt(tenant.get("webhook_secret_enc"))


def provider_key(tenant: dict[str, Any]) -> str | None:
    return decrypt(tenant.get("provider_key_enc"))


def get_config(tenant_id: int) -> dict[str, Any]:
    with tenant_conn(tenant_id) as c:
        r = row(c, "SELECT config, version FROM ai_settings WHERE tenant_id = :t", t=tenant_id)
    if not r:
        return default_config()
    return validate_config(r["config"])


def config_version(tenant_id: int) -> int:
    with tenant_conn(tenant_id) as c:
        r = row(c, "SELECT version FROM ai_settings WHERE tenant_id = :t", t=tenant_id)
    return int(r["version"]) if r else 0


def save_config(tenant_id: int, cfg: dict[str, Any], actor: str) -> dict[str, Any]:
    cfg = validate_config(cfg)
    payload = json.dumps(cfg, ensure_ascii=False)
    with tenant_conn(tenant_id) as c:
        r = row(c, """INSERT INTO ai_settings(tenant_id, config, version, updated_by) VALUES (:t, CAST(:c AS jsonb), 1, :u)
                      ON CONFLICT (tenant_id) DO UPDATE SET config = EXCLUDED.config, version = ai_settings.version + 1,
                        updated_by = EXCLUDED.updated_by, updated_at = now()
                      RETURNING version""", t=tenant_id, c=payload, u=actor)
        c.execute(text("INSERT INTO ai_settings_history(tenant_id, version, config, updated_by) VALUES (:t, :v, CAST(:c AS jsonb), :u)"),
                  {"t": tenant_id, "v": r["version"] if r else 1, "c": payload, "u": actor})
    audit(tenant_id, actor, "config.update", {"version": r["version"] if r else 1})
    return cfg


def config_history(tenant_id: int, limit: int = 20) -> list[dict[str, Any]]:
    with tenant_conn(tenant_id) as c:
        return rows(c, "SELECT version, updated_by, created_at, config FROM ai_settings_history WHERE tenant_id = :t ORDER BY id DESC LIMIT :l",
                    t=tenant_id, l=limit)


def audit(tenant_id: int, actor: str, action: str, detail: dict[str, Any] | None = None) -> None:
    with tenant_conn(tenant_id) as c:
        c.execute(text("INSERT INTO audit_logs(tenant_id, actor, action, detail) VALUES (:t, :a, :ac, CAST(:d AS jsonb))"),
                  {"t": tenant_id, "a": actor, "ac": action, "d": json.dumps(detail or {}, ensure_ascii=False, default=str)})


def audit_list(tenant_id: int, limit: int = 100) -> list[dict[str, Any]]:
    with tenant_conn(tenant_id) as c:
        return rows(c, "SELECT actor, action, detail, created_at FROM audit_logs WHERE tenant_id = :t ORDER BY id DESC LIMIT :l",
                    t=tenant_id, l=limit)


def delete_all_data(tenant_id: int, actor: str) -> None:
    """Xóa toàn bộ dữ liệu AI của tài khoản (kiến thức, bộ nhớ, nhật ký...). Không đụng tới dữ liệu Chatwoot."""
    with tenant_conn(tenant_id) as c:
        for tbl in ("drafts", "knowledge_suggestions", "ai_replies", "memories", "messages", "conversation_states",
                    "contact_settings", "chunks", "products", "documents", "usage_hourly", "ai_settings_history"):
            c.execute(text(f"DELETE FROM {tbl} WHERE tenant_id = :t"), {"t": tenant_id})
    with system_conn() as c:
        c.execute(text("UPDATE jobs SET status = 'cancelled' WHERE tenant_id = :t AND status = 'queued'"), {"t": tenant_id})
    audit(tenant_id, actor, "tenant.delete_data", {})
