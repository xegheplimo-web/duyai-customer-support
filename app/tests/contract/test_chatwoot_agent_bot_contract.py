"""Hợp đồng thật của Chatwoot v4.20.3 cho GET /inboxes/{id}/agent_bot."""
from __future__ import annotations

import httpx

from duyai.chatwoot import client as cw_client
from duyai.chatwoot.client import ChatwootClient
from tests.mock_chatwoot import MockChatwoot

# Trường khớp app/views/api/v1/models/_agent_bot.json.jbuilder của Chatwoot v4.20.3.
UPSTREAM_AGENT_BOT = {
    "id": 42,
    "name": "Trợ lý AI DuyAI",
    "description": "Trả lời khách bằng AI",
    "thumbnail": None,
    "outgoing_url": "http://duyai.internal:8000/webhooks/chatwoot/test-token",
    "bot_type": "webhook",
    "bot_config": {},
    "account_id": 7,
    "system_bot": False,
}


def test_client_unwraps_chatwoot_v4203_agent_bot_envelope():
    def upstream(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/v1/accounts/7/inboxes/1001/agent_bot"
        return httpx.Response(200, json={"agent_bot": dict(UPSTREAM_AGENT_BOT)})

    old_transport = cw_client._transport
    cw_client.set_transport(httpx.MockTransport(upstream))
    try:
        with ChatwootClient(token="user-token", base_url="http://chatwoot.test") as client:
            assert client.get_inbox_bot(7, 1001) == UPSTREAM_AGENT_BOT
    finally:
        cw_client.set_transport(old_transport)


def test_client_returns_none_for_empty_upstream_agent_bot_object():
    def upstream(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"agent_bot": {}})

    old_transport = cw_client._transport
    cw_client.set_transport(httpx.MockTransport(upstream))
    try:
        with ChatwootClient(token="user-token", base_url="http://chatwoot.test") as client:
            assert client.get_inbox_bot(7, 1001) is None
    finally:
        cw_client.set_transport(old_transport)


def test_mock_chatwoot_uses_upstream_agent_bot_envelope():
    mock = MockChatwoot()
    acc = mock.add_account(7, "Shop 7")
    user = mock.add_user("admin@shop.vn", "matkhau123", "Chủ shop", [(7, "administrator")])
    inbox = mock.add_inbox(7, "Website")
    acc["bots"][UPSTREAM_AGENT_BOT["id"]] = {**UPSTREAM_AGENT_BOT, "access_token": "bot-token"}
    acc["inboxes"][inbox]["agent_bot"] = UPSTREAM_AGENT_BOT["id"]

    with httpx.Client(base_url="http://chatwoot.test", transport=httpx.MockTransport(mock.handle)) as raw:
        r = raw.get(f"/api/v1/accounts/7/inboxes/{inbox}/agent_bot",
                    headers={"api_access_token": user["access_token"]})
    assert r.status_code == 200
    assert set(r.json()) == {"agent_bot"}
    assert r.json()["agent_bot"]["id"] == UPSTREAM_AGENT_BOT["id"]
    assert r.json()["agent_bot"]["outgoing_url"] == UPSTREAM_AGENT_BOT["outgoing_url"]

    acc["inboxes"][inbox]["agent_bot"] = None
    with httpx.Client(base_url="http://chatwoot.test", transport=httpx.MockTransport(mock.handle)) as raw:
        empty = raw.get(f"/api/v1/accounts/7/inboxes/{inbox}/agent_bot",
                        headers={"api_access_token": user["access_token"]})
    assert empty.status_code == 200
    assert empty.json() == {"agent_bot": {}}
