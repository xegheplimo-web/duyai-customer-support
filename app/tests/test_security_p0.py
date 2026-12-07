"""Kiểm thử hồi quy bảo mật P0: SSRF tệp đính kèm, IDOR, CSRF và webhook."""
from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager

import httpx
import pytest

from duyai.chatwoot import client as cw_client
from duyai.chatwoot.client import ChatwootClient, ChatwootError, to_internal
from duyai.config import reset_settings_cache

from .conftest import login, send_webhook, setup_account


@contextmanager
def capture_download_requests(handler: Callable[[httpx.Request], httpx.Response]) -> Iterator[list[httpx.Request]]:
    """Chặn mọi yêu cầu HTTP của lần tải thử và ghi lại để kiểm chứng."""
    seen: list[httpx.Request] = []

    def record(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    cw_client.set_transport(httpx.MockTransport(record))
    try:
        yield seen
    finally:
        cw_client.set_transport(None)


def test_to_internal_does_not_rewrite_foreign_active_storage_url():
    url = "http://evil.example/rails/active_storage/x"
    assert to_internal(url) == url


def test_download_rejects_metadata_endpoint_before_network():
    with capture_download_requests(lambda request: httpx.Response(200, content=b"secret")) as seen:
        with pytest.raises(ChatwootError):
            ChatwootClient().download("http://169.254.169.254/latest/meta-data", 1024)
    assert seen == []


def test_download_rejects_foreign_active_storage_url_before_network():
    with capture_download_requests(lambda request: httpx.Response(200, content=b"evil")) as seen:
        with pytest.raises(ChatwootError):
            ChatwootClient().download("http://evil.example/rails/active_storage/x", 1024)
    assert seen == []


@pytest.mark.parametrize("url", [
    "ftp://chatwoot.public/rails/active_storage/x",
    "http://user:pass@chatwoot.public/rails/active_storage/x",
    "http://chatwoot.public/rails/active_storage/x#fragment",
    "http:///rails/active_storage/x",
])
def test_download_rejects_unsafe_url_shapes_before_network(url: str):
    with capture_download_requests(lambda request: httpx.Response(200, content=b"bad")) as seen:
        with pytest.raises(ChatwootError):
            ChatwootClient().download(url, 1024)
    assert seen == []


def test_download_rewrites_trusted_public_attachment_url_to_internal():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "chatwoot.test"
        assert request.url.path == "/rails/active_storage/x"
        return httpx.Response(200, content=b"attachment-bytes")

    with capture_download_requests(handler) as seen:
        data = ChatwootClient().download("http://chatwoot.public/rails/active_storage/x", 1024)
    assert data == b"attachment-bytes"
    assert len(seen) == 1


def test_download_allows_explicit_extra_attachment_host(monkeypatch):
    monkeypatch.setenv("DUYAI_ATTACHMENT_ALLOWED_HOSTS", "cdn.example.com")
    reset_settings_cache()
    try:
        with capture_download_requests(lambda request: httpx.Response(200, content=b"cdn-bytes")) as seen:
            data = ChatwootClient().download("https://cdn.example.com/attachments/x", 1024)
        assert data == b"cdn-bytes"
        assert len(seen) == 1 and seen[0].url.host == "cdn.example.com"
    finally:
        reset_settings_cache()


def test_download_redirect_is_not_followed():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"location": "http://evil.example/stolen"})

    with capture_download_requests(handler) as seen:
        with pytest.raises(ChatwootError):
            ChatwootClient().download("http://chatwoot.public/rails/active_storage/x", 1024)
    assert len(seen) == 1
    assert seen[0].url.host == "chatwoot.test"


def test_account_idor_and_mutating_request_without_csrf_are_forbidden(app_client, cw):
    setup_account(app_client, cw, 1, "chu1@shop.vn")
    setup_account(app_client, cw, 2, "chu2@shop.vn")
    login(app_client, "chu1@shop.vn", "matkhau123")

    assert app_client.get("/api/a/2/setup").status_code == 403
    assert app_client.put("/api/a/1/config", json={}).status_code == 403


def test_webhook_account_mismatch_and_invalid_token_are_rejected(app_client, cw):
    api, tenant, inbox = setup_account(app_client, cw, 3, "chu3@shop.vn")
    assert api is not None and inbox is not None

    cw.add_account(4, "Shop khác")
    other_inbox = cw.add_inbox(4, "Website")
    other_contact = cw.add_contact(4, "Khách")
    other_conv = cw.add_conversation(4, other_inbox, other_contact)
    foreign_payload = cw.message_payload(4, other_conv, content="xin chào")

    assert send_webhook(app_client, tenant, foreign_payload).status_code == 403
    assert app_client.post("/webhooks/chatwoot/token-khong-ton-tai", json=foreign_payload).status_code == 404
