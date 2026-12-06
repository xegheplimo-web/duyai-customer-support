"""Chạy Chatwoot giả lập qua HTTP (cổng 3000) để kiểm tra giao diện end-to-end bằng trình duyệt.

  python -m tests.e2e.mock_chatwoot_server

Có thêm trang /demo/conversation/<id> mô phỏng cửa sổ hội thoại Chatwoot nhúng tab "Trợ lý AI" (Dashboard App).
"""
from __future__ import annotations

import json
import os

import httpx
import uvicorn
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response

from tests.mock_chatwoot import MockChatwoot

MOCK = MockChatwoot()
MOCK.add_account(1, "Shop Đệm Hơi Duy")
MOCK.add_user("chu@demhoi.vn", "matkhau123", "Duy (chủ shop)", [(1, "administrator")])
MOCK.add_user("nhanvien@demhoi.vn", "matkhau123", "Lan (nhân viên)", [(1, "agent")])
INBOX = MOCK.add_inbox(1, "Website demhoi.vn")
MOCK.add_inbox(1, "Facebook Fanpage", "Channel::FacebookPage")
CONTACTS = [MOCK.add_contact(1, n, p) for n, p in [("Chị Lan", "0901000001"), ("Anh Tuấn (đại lý)", "0901000002"), ("Hùng bạn thân", "0901000003")]]
CONVS = [MOCK.add_conversation(1, INBOX, c) for c in CONTACTS]
PANEL = os.environ.get("PANEL_URL", "http://localhost:3100/panel")

DEMO = """<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Chatwoot – hội thoại</title>
<style>body{margin:0;font-family:system-ui;display:flex;height:100vh}.l{flex:1;padding:20px;background:#f8f9fb}
.r{width:420px;border-left:1px solid #ddd;display:flex;flex-direction:column}.r h4{margin:0;padding:10px 14px;border-bottom:1px solid #ddd}
iframe{flex:1;border:0}</style></head><body>
<div class="l"><h3>Chatwoot (giả lập) – Hội thoại #CONV với CONTACT</h3><p>Khung bên phải là tab <b>Trợ lý AI</b> (Dashboard App) do DuyAI tự tạo.</p></div>
<div class="r"><h4>Trợ lý AI</h4><iframe id="app" src="PANEL"></iframe></div>
<script>
const ctx = {event: "appContext", data: {conversation: {id: CONV, account_id: 1, meta: {sender: {id: CID, name: "CONTACT"}}},
  contact: {id: CID, name: "CONTACT"}, currentAgent: {id: 1, name: "Duy"}}};
window.addEventListener("message", (e) => { if (e.data === "chatwoot-dashboard-app:fetch-info")
  document.getElementById("app").contentWindow.postMessage(JSON.stringify(ctx), "*"); });
</script></body></html>"""


async def app(scope, receive, send):  # type: ignore[no-untyped-def]
    if scope["type"] != "http":
        return
    req = Request(scope, receive)
    if req.url.path.startswith("/demo/conversation/"):
        conv = int(req.url.path.rsplit("/", 1)[1])
        c = MOCK.accounts[1]["conversations"][conv]
        contact = MOCK.accounts[1]["contacts"][c["contact_id"]]
        html = DEMO.replace("PANEL", PANEL).replace("CONV", str(conv)).replace("CID", str(contact["id"])).replace("CONTACT", contact["name"])
        return await HTMLResponse(html)(scope, receive, send)
    if req.url.path == "/demo/state":
        return await JSONResponse({"sent": [c.__dict__ for c in MOCK.sent()], "convs": CONVS, "contacts": CONTACTS,
                                   "inbox": INBOX})(scope, receive, send)
    if req.url.path == "/demo/payload":
        q = req.query_params
        p = MOCK.message_payload(1, int(q["conv"]), content=q["content"], kind=q.get("kind", "incoming"),
                                 sender_type=q.get("sender", "contact"))
        return await JSONResponse(p)(scope, receive, send)
    body = await req.body()
    hreq = httpx.Request(req.method, str(req.url), headers=[(k, v) for k, v in req.headers.items()], content=body)
    resp = MOCK.handle(hreq)
    await Response(content=resp.content, status_code=resp.status_code,
                   media_type=resp.headers.get("content-type", "application/json"))(scope, receive, send)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=int(os.environ.get("MOCK_PORT", "3000")), log_level="warning")
    json  # noqa: B018
