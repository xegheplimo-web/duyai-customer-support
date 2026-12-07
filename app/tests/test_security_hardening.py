"""Kiểm thử hồi quy cho các vá bảo mật vận hành: chữ ký webhook, healthz tối thiểu và chẩn đoán quản trị."""
from __future__ import annotations

import json
import logging
from types import SimpleNamespace

from duyai import tenants
from duyai.ai import inbound
from duyai.config import reset_settings_cache
from duyai.db import rows, tenant_conn
from duyai.web import routes

from .conftest import chatwoot_signature_headers, login, send_webhook, setup_account, webhook_body


def _conversation(cw, account_id: int, inbox: int) -> int:
    contact = cw.add_contact(account_id, "Khách kiểm thử")
    return cw.add_conversation(account_id, inbox, contact)


def test_connect_stores_agent_bot_webhook_secret_encrypted(app_client, cw):
    _api, tenant, _inbox = setup_account(app_client, cw, 301, "secret@shop.vn")
    bot = next(iter(cw.accounts[301]["bots"].values()))
    stored = tenants.get(tenant["id"])
    assert stored is not None
    assert stored.get("webhook_secret_enc")
    assert stored["webhook_secret_enc"] != bot["secret"]
    assert tenants.webhook_secret(stored) == bot["secret"]


def test_valid_chatwoot_hmac_is_accepted(app_client, cw):
    _api, tenant, inbox = setup_account(app_client, cw, 302, "valid-hmac@shop.vn")
    conv = _conversation(cw, 302, inbox)
    payload = cw.message_payload(302, conv, content="xin chào")
    r = send_webhook(app_client, tenant, payload, delivery="delivery-valid-302")
    assert r.status_code == 200, r.text
    assert r.json().get("stored") is True


def test_missing_or_invalid_chatwoot_signature_is_rejected(app_client, cw):
    _api, tenant, inbox = setup_account(app_client, cw, 303, "bad-hmac@shop.vn")
    conv = _conversation(cw, 303, inbox)
    payload = cw.message_payload(303, conv, content="xin chào")

    missing = send_webhook(app_client, tenant, payload, sign=False)
    assert missing.status_code == 401
    invalid = send_webhook(app_client, tenant, payload, secret="wrong-test-webhook-secret")
    assert invalid.status_code == 401
    assert "wrong-test-webhook-secret" not in invalid.text
    with tenant_conn(tenant["id"]) as c:
        assert rows(c, "SELECT id FROM messages WHERE tenant_id = :t", t=tenant["id"]) == []


def test_missing_tenant_webhook_secret_fails_closed(app_client, cw):
    _api, tenant, inbox = setup_account(app_client, cw, 304, "missing-secret@shop.vn")
    conv = _conversation(cw, 304, inbox)
    bot = next(iter(cw.accounts[304]["bots"].values()))
    tenants.update(tenant["id"], webhook_secret_enc=None)
    fresh = tenants.get(tenant["id"])
    assert fresh is not None and tenants.webhook_secret(fresh) is None

    payload = cw.message_payload(304, conv, content="xin chào")
    r = send_webhook(app_client, fresh, payload, secret=bot["secret"])
    assert r.status_code == 403
    assert "secret" in r.json()["error"].lower()


def test_valid_replay_with_same_delivery_id_returns_duplicate(app_client, cw):
    _api, tenant, inbox = setup_account(app_client, cw, 305, "replay@shop.vn")
    conv = _conversation(cw, 305, inbox)
    payload = cw.message_payload(305, conv, content="xin chào")

    first = send_webhook(app_client, tenant, payload, delivery="delivery-replay-305")
    second = send_webhook(app_client, tenant, payload, delivery="delivery-replay-305")
    assert first.status_code == 200, first.text
    assert second.status_code == 200, second.text
    assert second.json()["duplicate"] is True


def test_public_healthz_is_minimal(app_client):
    r = app_client.get("/healthz")
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["version"]
    for key in ("db", "redis", "jobs_queued", "jobs_failed_24h"):
        assert key not in body
    assert set(body) == {"ok", "version"}


def test_readyz_is_loopback_only_and_returns_no_diagnostic_details(app_client):
    assert app_client.get("/readyz").status_code == 404
    request = SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"))
    response = routes.readyz(request)  # type: ignore[arg-type]
    assert response.status_code == 200
    assert json.loads(response.body) == {"ok": True}


def test_diag_requires_authenticated_super_admin(app_client, cw, monkeypatch):
    email = "diag@shop.vn"
    setup_account(app_client, cw, 306, email)

    app_client.cookies.clear()
    assert app_client.get("/api/diag").status_code == 401

    login(app_client, email, "matkhau123")
    assert app_client.get("/api/diag").status_code == 403

    monkeypatch.setenv("DUYAI_SUPER_ADMIN_EMAILS", email)
    reset_settings_cache()
    try:
        r = app_client.get("/api/diag")
        assert r.status_code == 200, r.text
        body = r.json()
        assert {"db", "redis", "jobs_queued", "jobs_failed_24h"}.issubset(body)
    finally:
        reset_settings_cache()


def test_backfill_webhook_secret_restores_existing_tenant(app_client, cw):
    api, tenant, _inbox = setup_account(app_client, cw, 307, "backfill@shop.vn")
    bot = next(iter(cw.accounts[307]["bots"].values()))
    tenants.update(tenant["id"], webhook_secret_enc=None)
    assert tenants.webhook_secret(tenants.get(tenant["id"]) or {}) is None

    r = api.post("/setup/backfill-webhook-secret")
    assert r.status_code == 200, r.text
    restored = tenants.get(tenant["id"])
    assert restored is not None
    assert tenants.webhook_secret(restored) == bot["secret"]


def test_webhook_secrets_body_signature_and_url_token_are_not_logged(app_client, cw, monkeypatch, caplog):
    _api, tenant, inbox = setup_account(app_client, cw, 308, "no-log@shop.vn")
    conv = _conversation(cw, 308, inbox)
    payload = cw.message_payload(308, conv, content="raw-body-sentinel-308")
    body = webhook_body(payload)
    secret = tenants.webhook_secret(tenant)
    assert secret
    signed = chatwoot_signature_headers(secret, body, timestamp="1765080000")

    def broken_handle(*_args, **_kwargs):
        raise RuntimeError("controlled test failure")

    monkeypatch.setattr(inbound, "handle", broken_handle)
    with caplog.at_level(logging.ERROR, logger="duyai"):
        try:
            r = app_client.post(f"/webhooks/chatwoot/{tenant['webhook_token']}", content=body,
                                headers={**signed, "Content-Type": "application/json"})
            assert r.status_code == 500
        except RuntimeError as e:
            assert str(e) == "controlled test failure"
    assert tenant["webhook_token"] not in caplog.text
    assert secret not in caplog.text
    assert signed["X-Chatwoot-Signature"] not in caplog.text
    assert "raw-body-sentinel-308" not in caplog.text
