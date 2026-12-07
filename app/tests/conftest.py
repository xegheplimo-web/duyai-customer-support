"""Thiết lập kiểm thử: PostgreSQL + pgvector và Redis THẬT, Chatwoot giả lập, mô hình AI giả lập có hành vi xác định.

Biến môi trường (mặc định phù hợp môi trường CI cục bộ):
  TEST_PG_ADMIN  postgresql://postgres@127.0.0.1:5433/postgres
  TEST_PG_APP    duyai_app:apppass
  TEST_REDIS     redis://127.0.0.1:6380/15
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import tempfile
import time

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import create_engine, text

PG_ADMIN = os.environ.get("TEST_PG_ADMIN", "postgresql+psycopg://postgres@127.0.0.1:5433/postgres")
APP_USER, APP_PW = os.environ.get("TEST_PG_APP", "duyai_app:apppass").split(":")
DB_NAME = "duyai_pytest"
HOSTPORT = re.search(r"@([^/]+)/", PG_ADMIN).group(1)  # type: ignore[union-attr]

os.environ.update({
    "DUYAI_SECRET_KEY": "test-secret-key",
    "DUYAI_MASTER_KEY": Fernet.generate_key().decode(),
    "DUYAI_DATABASE_URL": f"postgresql://{APP_USER}:{APP_PW}@{HOSTPORT}/{DB_NAME}",
    "DUYAI_DATABASE_ADMIN_URL": PG_ADMIN.rsplit("/", 1)[0] + f"/{DB_NAME}",
    "DUYAI_REDIS_URL": os.environ.get("TEST_REDIS", "redis://127.0.0.1:6380/15"),
    "DUYAI_UPLOAD_DIR": tempfile.mkdtemp(prefix="duyai-up-"),
    "DUYAI_PUBLIC_URL": "http://testserver",
    "DUYAI_WEBHOOK_BASE_URL": "http://testserver",
    "CHATWOOT_INTERNAL_URL": "http://chatwoot.test",
    "CHATWOOT_PUBLIC_URL": "http://chatwoot.public",
    "LLM_PROVIDER": "fake",
    "EMBED_PROVIDER": "hash",
    "EMBED_DIM": "64",
    "DUYAI_DEBOUNCE_SECONDS": "0",
    "MODEL_PRICES_JSON": '{"fake": [1.0, 3.0]}',
})

from duyai import db, redis_client, tenants  # noqa: E402
from duyai.chatwoot import client as cw_client  # noqa: E402
from duyai.config import reset_settings_cache  # noqa: E402
from duyai.providers import registry  # noqa: E402
from duyai.providers.local import FakeChat, HashEmbed  # noqa: E402

from .mock_chatwoot import MockChatwoot  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def database():
    reset_settings_cache()
    eng = create_engine(PG_ADMIN, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {DB_NAME} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {DB_NAME}"))
        exists = c.execute(text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_USER}).first()
        if not exists:
            c.execute(text(f"CREATE ROLE {APP_USER} LOGIN PASSWORD '{APP_PW}'"))
    eng.dispose()
    adb = create_engine(os.environ["DUYAI_DATABASE_ADMIN_URL"].replace("postgresql://", "postgresql+psycopg://"))
    with adb.begin() as c:
        for ext in ("vector", "unaccent", "pg_trgm"):
            c.execute(text(f"CREATE EXTENSION IF NOT EXISTS {ext}"))
    adb.dispose()
    db.run_migrations()
    db.assert_not_superuser()
    yield
    db.dispose_engine()


@pytest.fixture(autouse=True)
def clean(database):
    adb = create_engine(os.environ["DUYAI_DATABASE_ADMIN_URL"].replace("postgresql://", "postgresql+psycopg://"))
    with adb.begin() as c:
        c.execute(text("TRUNCATE tenants, login_sessions, jobs RESTART IDENTITY CASCADE"))
    adb.dispose()
    redis_client.reset_redis()
    redis_client.get_redis().flushdb()
    yield


@pytest.fixture()
def fake_llm():
    chat, embed = FakeChat(), HashEmbed(64)
    registry.set_override(chat=chat, embed=embed)
    yield chat
    registry.set_override()


@pytest.fixture()
def cw():
    mock = MockChatwoot()
    cw_client.set_transport(httpx.MockTransport(mock.handle))
    yield mock
    cw_client.set_transport(None)


@pytest.fixture()
def app_client(fake_llm, cw):
    from fastapi.testclient import TestClient

    from duyai.web.app import create_app
    with TestClient(create_app(), base_url="http://testserver") as c:
        yield c


def login(client, email: str, password: str) -> str:
    """Đăng nhập như người dùng thật, trả về CSRF token."""
    client.cookies.clear()
    r = client.post("/login", data={"email": email, "password": password}, follow_redirects=False)
    assert r.status_code == 303, r.text
    s = client.get("/api/sso")
    assert s.status_code == 200, s.text
    return s.json()["csrf"]


class Api:
    def __init__(self, client, account_id: int, csrf: str):
        self.c, self.a, self.h = client, account_id, {"X-CSRF-Token": csrf}

    def get(self, path: str, **kw):
        return self.c.get(f"/api/a/{self.a}{path}", **kw)

    def post(self, path: str, json=None, **kw):
        return self.c.post(f"/api/a/{self.a}{path}", json=json, headers=self.h, **kw)

    def put(self, path: str, json=None):
        return self.c.put(f"/api/a/{self.a}{path}", json=json, headers=self.h)

    def patch(self, path: str, json=None):
        return self.c.patch(f"/api/a/{self.a}{path}", json=json, headers=self.h)

    def delete(self, path: str):
        return self.c.delete(f"/api/a/{self.a}{path}", headers=self.h)


def run_jobs() -> int:
    from duyai.jobs import handlers  # noqa: F401
    from duyai.jobs.queue import run_due
    return run_due()


def setup_account(client, cw: MockChatwoot, account_id: int, email: str, *, mode: str = "auto", kb_text: str | None = None):
    """Đi hết quy trình tự thiết lập bằng API như một khách hàng mới."""
    if account_id not in cw.accounts:
        cw.add_account(account_id, f"Shop {account_id}")
    if email not in cw.users:
        cw.add_user(email, "matkhau123", f"Chủ shop {account_id}", [(account_id, "administrator")])
    inbox = cw.add_inbox(account_id, "Website")
    csrf = login(client, email, "matkhau123")
    api = Api(client, account_id, csrf)
    r = api.post("/setup/connect")
    assert r.status_code == 200, r.text
    assert api.post("/setup/inboxes", {"inbox_ids": [inbox]}).status_code == 200
    if kb_text:
        assert api.post("/kb/text", {"title": "Bảng giá", "content": kb_text}).status_code == 200
        run_jobs()
    assert api.post("/setup/activate", {"mode": mode}).status_code == 200
    from duyai import tenants
    t = tenants.get_by_account(account_id)
    return api, t, inbox


def webhook_body(payload: dict) -> bytes:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()


def chatwoot_signature_headers(secret: str, body: bytes, *, timestamp: str | None = None) -> dict[str, str]:
    ts = timestamp or str(int(time.time()))
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
    return {"X-Chatwoot-Timestamp": ts, "X-Chatwoot-Signature": f"sha256={sig}"}


def send_webhook(client, tenant: dict, payload: dict, *, secret: str | None = None, delivery: str | None = None,
                 sign: bool = True, timestamp: str | None = None):
    body = webhook_body(payload)
    headers = {"Content-Type": "application/json"}
    if sign:
        if secret is None:
            secret = tenants.webhook_secret(tenant)
        assert secret, "tenant phải có webhook secret trong bài kiểm thử này"
        headers.update(chatwoot_signature_headers(secret, body, timestamp=timestamp))
    if delivery:
        headers["X-Chatwoot-Delivery"] = delivery
    return client.post(f"/webhooks/chatwoot/{tenant['webhook_token']}", content=body, headers=headers)
