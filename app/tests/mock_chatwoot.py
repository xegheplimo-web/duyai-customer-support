"""Máy chủ Chatwoot giả lập (đúng các API mà DuyAI sử dụng) để kiểm thử tự động.

Ghi lại mọi lời gọi để kiểm chứng: tin nhắn nào đã được gửi, bằng token nào, vào hội thoại nào.
"""
from __future__ import annotations

import itertools
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

import httpx


@dataclass
class Call:
    method: str
    path: str
    body: Any
    token: str | None


@dataclass
class MockChatwoot:
    users: dict[str, dict[str, Any]] = field(default_factory=dict)       # email -> user
    accounts: dict[int, dict[str, Any]] = field(default_factory=dict)
    calls: list[Call] = field(default_factory=list)
    files: dict[str, bytes] = field(default_factory=dict)
    ids: Any = field(default_factory=lambda: itertools.count(1000))
    msg_ids: Any = field(default_factory=lambda: itertools.count(50_000))

    # ------------------------------------------------------------ dựng dữ liệu
    def add_account(self, account_id: int, name: str) -> dict[str, Any]:
        acc = {"id": account_id, "name": name, "inboxes": {}, "bots": {}, "apps": {}, "contacts": {}, "conversations": {}}
        self.accounts[account_id] = acc
        return acc

    def add_user(self, email: str, password: str, name: str, memberships: list[tuple[int, str]]) -> dict[str, Any]:
        u = {"id": next(self.ids), "email": email, "password": password, "name": name, "access_token": f"user-{email}",
             "accounts": [{"id": a, "name": self.accounts[a]["name"], "role": r} for a, r in memberships]}
        self.users[email] = u
        return u

    def add_inbox(self, account_id: int, name: str, channel: str = "Channel::WebWidget") -> int:
        iid = next(self.ids)
        self.accounts[account_id]["inboxes"][iid] = {"id": iid, "name": name, "channel_type": channel, "agent_bot": None,
                                                     "website_token": f"wt{iid}"}
        return iid

    def add_contact(self, account_id: int, name: str, phone: str = "") -> int:
        cid = next(self.ids)
        self.accounts[account_id]["contacts"][cid] = {"id": cid, "name": name, "phone_number": phone, "email": None}
        return cid

    def add_conversation(self, account_id: int, inbox_id: int, contact_id: int) -> int:
        conv = len(self.accounts[account_id]["conversations"]) + 1
        self.accounts[account_id]["conversations"][conv] = {"id": conv, "inbox_id": inbox_id, "contact_id": contact_id, "status": "pending"}
        return conv

    # ------------------------------------------------------------ webhook giống Chatwoot gửi
    def message_payload(self, account_id: int, conv: int, *, content: str, kind: str = "incoming", sender_type: str = "contact",
                        sender_id: int | None = None, private: bool = False, message_id: int | None = None,
                        attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        acc = self.accounts[account_id]
        c = acc["conversations"][conv]
        contact = acc["contacts"][c["contact_id"]]
        if sender_type == "contact":
            sender = {"id": contact["id"], "name": contact["name"], "type": "contact"}
        elif sender_type == "agent_bot":
            sender = {"id": sender_id or 1, "name": "Bot", "type": "agent_bot"}
        else:
            sender = {"id": sender_id or 7, "name": "Nhân viên", "type": "user"}
        return {
            "event": "message_created", "id": message_id or next(self.msg_ids), "content": content, "message_type": kind,
            "content_type": "text", "private": private, "created_at": datetime.now(timezone.utc).isoformat(),
            "sender": sender, "account": {"id": account_id, "name": acc["name"]},
            "inbox": {"id": c["inbox_id"]}, "attachments": attachments or [],
            "conversation": {"id": conv, "inbox_id": c["inbox_id"], "status": c["status"],
                             "contact_inbox": {"contact_id": contact["id"]},
                             "meta": {"sender": {"id": contact["id"], "name": contact["name"]}}},
        }

    # ------------------------------------------------------------ tra cứu kết quả
    def sent(self, account_id: int | None = None, conv: int | None = None, private: bool | None = None) -> list[Call]:
        out = []
        for c in self.calls:
            m = re.match(r"/api/v1/accounts/(\d+)/conversations/(\d+)/messages$", c.path)
            if c.method != "POST" or not m:
                continue
            if account_id and int(m.group(1)) != account_id:
                continue
            if conv and int(m.group(2)) != conv:
                continue
            if private is not None and bool(c.body.get("private")) != private:
                continue
            out.append(c)
        return out

    def public_replies(self, account_id: int, conv: int) -> list[str]:
        return [c.body["content"] for c in self.sent(account_id, conv, private=False)]

    # ------------------------------------------------------------ xử lý HTTP
    def _who(self, req: httpx.Request) -> tuple[str, Any]:
        tok = req.headers.get("api_access_token")
        if not tok and req.headers.get("access-token"):
            uid = req.headers.get("uid")
            u = self.users.get(uid or "")
            if u and req.headers.get("access-token") == f"devise-{u['email']}":
                return "user", u
            return "none", None
        for u in self.users.values():
            if u["access_token"] == tok:
                return "user", u
        for acc in self.accounts.values():
            for b in acc["bots"].values():
                if b["access_token"] == tok:
                    return "bot", b
        return "none", None

    def handle(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        body: Any = None
        if req.content:
            try:
                body = json.loads(req.content)
            except json.JSONDecodeError:
                body = req.content
        self.calls.append(Call(req.method, path, body, req.headers.get("api_access_token")))
        j = lambda data, status=200: httpx.Response(status, json=data)  # noqa: E731

        if path.startswith("/files/"):
            data = self.files.get(path[7:])
            return httpx.Response(200, content=data) if data is not None else httpx.Response(404)
        if path == "/auth/sign_in" and req.method == "POST":
            u = self.users.get(body.get("email"))
            if not u or u["password"] != body.get("password"):
                return j({"errors": ["Invalid login credentials"]}, 401)
            return j({"data": {"id": u["id"], "email": u["email"], "name": u["name"], "access_token": u["access_token"],
                               "accounts": u["accounts"]}})
        kind, who = self._who(req)
        if kind == "none":
            return j({"error": "unauthorized"}, 401)
        if path == "/api/v1/profile":
            if kind != "user":
                return j({"error": "unauthorized"}, 401)
            return j({"id": who["id"], "email": who["email"], "name": who["name"], "access_token": who["access_token"], "accounts": who["accounts"]})
        m = re.match(r"/api/v1/accounts/(\d+)(/.*)$", path)
        if not m:
            return j({"error": "not found"}, 404)
        aid, rest = int(m.group(1)), m.group(2)
        acc = self.accounts.get(aid)
        if not acc:
            return j({"error": "not found"}, 404)
        role = None
        if kind == "user":
            mem = next((a for a in who["accounts"] if a["id"] == aid), None)
            if not mem:
                return j({"error": "forbidden"}, 401)
            role = mem["role"]
        else:
            if who["account_id"] != aid:
                return j({"error": "forbidden"}, 401)
            allowed = re.match(r"/conversations/\d+/(messages|toggle_status|toggle_typing_status)$", rest)
            if not allowed or req.method != "POST":
                return j({"error": "bot not allowed"}, 401)
        admin_only = rest.startswith("/agent_bots") or rest.startswith("/dashboard_apps") or (rest == "/inboxes" and req.method == "POST") \
            or rest.endswith("/set_agent_bot")
        if admin_only and role != "administrator":
            return j({"error": "You are not authorized to do this action"}, 401 if False else 403)

        if rest == "/inboxes" and req.method == "GET":
            return j({"payload": [{k: v for k, v in i.items() if k != "agent_bot"} for i in acc["inboxes"].values()]})
        if rest == "/inboxes" and req.method == "POST":
            iid = self.add_inbox(aid, body["name"])
            return j({**acc["inboxes"][iid], "web_widget_script": f"<script>window.chatwootSettings={{}};/*wt{iid}*/</script>"})
        mm = re.match(r"/inboxes/(\d+)/(set_agent_bot|agent_bot)$", rest)
        if mm:
            ib = acc["inboxes"].get(int(mm.group(1)))
            if not ib:
                return j({"error": "not found"}, 404)
            if mm.group(2) == "set_agent_bot":
                ib["agent_bot"] = body.get("agent_bot")
                return httpx.Response(204)
            bot = acc["bots"].get(ib["agent_bot"]) if ib["agent_bot"] else None
            payload = {k: v for k, v in bot.items() if k != "access_token"} if bot else {}
            return j({"agent_bot": payload})
        if rest == "/agent_bots" and req.method == "GET":
            return j([{k: v for k, v in b.items() if k != "access_token"} for b in acc["bots"].values()])
        if rest == "/agent_bots" and req.method == "POST":
            bid = next(self.ids)
            acc["bots"][bid] = {"id": bid, "name": body["name"], "outgoing_url": body["outgoing_url"], "account_id": aid,
                                "access_token": f"bot-{aid}-{bid}", "secret": f"bot-webhook-secret-{aid}-{bid}"}
            return j(acc["bots"][bid])
        mm = re.match(r"/agent_bots/(\d+)(/reset_access_token)?$", rest)
        if mm:
            b = acc["bots"].get(int(mm.group(1)))
            if not b:
                return j({"error": "not found"}, 404)
            if mm.group(2):
                b["access_token"] = f"bot-{aid}-{b['id']}-r{next(self.ids)}"
                return j(b)
            if req.method == "PATCH":
                b.update({k: v for k, v in body.items() if k in ("outgoing_url", "name")})
            if req.method == "DELETE":
                acc["bots"].pop(b["id"])
                return httpx.Response(204)
            return j({k: v for k, v in b.items() if k != "access_token"})
        if rest == "/dashboard_apps":
            if req.method == "POST":
                app_id = next(self.ids)
                acc["apps"][app_id] = {"id": app_id, "title": body["title"], "content": body["content"]}
                return j(acc["apps"][app_id])
            return j(list(acc["apps"].values()))
        mm = re.match(r"/contacts/(\d+)$", rest)
        if mm:
            c = acc["contacts"].get(int(mm.group(1)))
            return j({"payload": c}) if c else j({"error": "not found"}, 404)
        if rest == "/contacts/search":
            q = (req.url.params.get("q") or "").lower()
            return j({"payload": [c for c in acc["contacts"].values() if q in c["name"].lower()]})
        mm = re.match(r"/conversations/(\d+)(/.*)?$", rest)
        if mm:
            conv = acc["conversations"].get(int(mm.group(1)))
            if not conv:
                return j({"error": "not found"}, 404)
            sub = mm.group(2) or ""
            contact = acc["contacts"][conv["contact_id"]]
            if sub == "":
                return j({"id": conv["id"], "account_id": aid, "inbox_id": conv["inbox_id"], "status": conv["status"],
                          "meta": {"sender": {"id": contact["id"], "name": contact["name"]}}})
            if sub == "/messages" and req.method == "POST":
                return j({"id": next(self.msg_ids), "content": body.get("content"), "private": body.get("private", False)})
            if sub == "/toggle_status":
                conv["status"] = body.get("status")
                return j({"payload": {"success": True, "current_status": conv["status"]}})
            if sub == "/toggle_typing_status":
                return httpx.Response(200)
        return j({"error": "not found"}, 404)
