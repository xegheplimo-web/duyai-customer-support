"""Kiểm thử API, phân quyền, bảo mật, chi phí, bộ nhớ, giao diện."""
from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import text

from duyai import tenants
from duyai.billing import usage
from duyai.db import rows, tenant_conn

from .conftest import Api, login, run_jobs, send_webhook, setup_account

KB = "Đệm hơi Intex 1m5 x 2m - 450.000đ\nĐệm hơi Intex 1m8 x 2m - 520.000đ\nChính sách: đổi mới trong 7 ngày nếu lỗi nhà sản xuất"


def test_csrf_and_login_required(app_client, cw):
    api, t, _ = setup_account(app_client, cw, 100, "x@shop.vn")
    assert app_client.put("/api/a/100/config", json={}).status_code == 403          # thiếu CSRF
    assert app_client.put("/api/a/100/config", json={}, headers={"X-CSRF-Token": "sai"}).status_code == 403
    app_client.cookies.clear()
    assert app_client.get("/api/a/100/config").status_code == 401
    r = app_client.post("/login", data={"email": "x@shop.vn", "password": "sai"})
    assert r.status_code == 401 and "không đúng" in r.text


def test_agent_role_limits(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 101, "admin@shop.vn")
    cw.add_user("nv@shop.vn", "matkhau123", "Nhân viên", [(101, "agent")])
    csrf = login(app_client, "nv@shop.vn", "matkhau123")
    nv = Api(app_client, 101, csrf)
    assert nv.get("/config").status_code == 200
    assert nv.put("/config", nv.get("/config").json()["config"]).status_code == 403
    assert nv.post("/setup/connect").status_code == 403
    assert nv.post("/delete-data", {"confirm": "XOA"}).status_code == 403
    # nhân viên vẫn dùng được tab Trợ lý AI trong hội thoại
    contact = cw.add_contact(101, "Khách")
    conv = cw.add_conversation(101, inbox, contact)
    assert nv.post(f"/conversations/{conv}/mode", {"mode": "suggest"}).status_code == 200
    # nhưng không với hội thoại không tồn tại/không thuộc tài khoản
    assert nv.get("/conversations/999").status_code == 404


def test_pages_render(app_client, cw):
    setup_account(app_client, cw, 102, "p@shop.vn")
    for page in ("setup", "knowledge", "settings", "contacts", "playground", "logs", "plan"):
        r = app_client.get(f"/a/102/{page}")
        assert r.status_code == 200 and 'meta name="csrf"' in r.text, page
    settings = app_client.get("/a/102/settings")
    assert "btnNlMic" in settings.text and "Nhập bằng giọng nói" in settings.text
    assert "webkitSpeechRecognition" in app_client.get("/static/app.js").text
    assert app_client.get("/a/999/setup").status_code == 403
    assert app_client.get("/panel").status_code == 200
    assert app_client.get("/healthz").json()["ok"] is True
    assert app_client.get("/static/app.js").status_code == 200


def test_login_page_does_not_offer_disabled_signup(app_client):
    r = app_client.get("/login")
    assert r.status_code == 200
    assert "Đăng ký miễn phí" not in r.text


def test_sso_from_chatwoot_cookie(app_client, cw):
    import json
    from urllib.parse import quote
    cw.add_account(103, "Shop SSO")
    cw.add_user("sso@shop.vn", "pw", "SSO", [(103, "administrator")])
    app_client.cookies.clear()
    cookie = quote(json.dumps({"access-token": "devise-sso@shop.vn", "client": "abc", "uid": "sso@shop.vn", "token-type": "Bearer"}))
    app_client.cookies.set("cw_d_session_info", cookie)
    r = app_client.get("/api/sso")
    assert r.status_code == 200 and r.json()["accounts"][0]["id"] == 103
    app_client.cookies.clear()
    app_client.cookies.set("cw_d_session_info", quote(json.dumps({"access-token": "sai", "client": "x", "uid": "sso@shop.vn"})))
    assert app_client.get("/api/sso").status_code == 401


def test_cost_limits_and_anomaly_pause(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 104, "cost@shop.vn", kb_text=KB, mode="auto")
    # Trần chi phí theo giờ rất thấp → tự động chuyển sang Chờ duyệt, không gửi thẳng cho khách
    from duyai.db import system_conn
    with system_conn() as c:
        c.execute(text("""UPDATE plans SET limits = limits || '{"hourly_cost_usd": 0.0001}'::jsonb WHERE code = 'free'"""))
    try:
        usage.record(t["id"], tokens_in=1000, tokens_out=1000, cost_usd=0.01)
        contact = cw.add_contact(104, "K")
        conv = cw.add_conversation(104, inbox, contact)
        send_webhook(app_client, t, cw.message_payload(104, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
        run_jobs()
        assert cw.public_replies(104, conv) == []
        assert tenants.get(t["id"])["auto_paused_reason"]
        plan = api.get("/plan").json()
        assert plan["auto_paused_reason"] and plan["items"]
        assert api.post("/plan/resume-auto").status_code == 200
    finally:
        with system_conn() as c:
            c.execute(text("""UPDATE plans SET limits = limits || '{"hourly_cost_usd": 0.5}'::jsonb WHERE code = 'free'"""))


def test_message_quota(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 105, "quota@shop.vn", kb_text=KB, mode="auto")
    with tenant_conn(t["id"]) as c:
        c.execute(text("INSERT INTO usage_counters(tenant_id, period, ai_messages) VALUES (:t, :p, 300) ON CONFLICT (tenant_id, period) DO UPDATE SET ai_messages = 300"), {"t": t["id"], "p": usage.period_now()})
    contact = cw.add_contact(105, "K")
    conv = cw.add_conversation(105, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(105, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()
    assert cw.sent(105) == []
    with tenant_conn(t["id"]) as c:
        assert rows(c, "SELECT outcome FROM ai_replies")[0]["outcome"] == "skipped"
    assert any(w["key"] == "ai_messages" for w in api.get("/plan").json()["warnings"])


def test_memory_lifecycle(app_client, cw, fake_llm):
    api, t, inbox = setup_account(app_client, cw, 106, "mem@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(106, "Chị Mai")
    conv = cw.add_conversation(106, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(106, conv, content="Chị cần tìm đệm hơi Intex 1m8 x 2m cho con, giá bao nhiêu?"))
    run_jobs()
    from duyai.ai import memory
    n = memory.extract_from_conversation(tenants.get(t["id"]), contact, conv)
    assert n >= 1
    mems = api.get(f"/contacts/{contact}").json()["memories"]
    assert mems and mems[0]["source"] == "ai"
    assert api.patch(f"/memories/{mems[0]['id']}", {"confirm": True}).status_code == 200
    assert api.post(f"/contacts/{contact}/memories", {"kind": "preference", "content": "Thích màu xanh"}).status_code == 200
    assert len(api.get(f"/contacts/{contact}").json()["memories"]) == len(mems) + 1
    # Tắt bộ nhớ cho liên hệ → không đưa bộ nhớ vào prompt
    api.put(f"/contacts/{contact}", {"memory_mode": "off"})
    fake_llm.calls.clear()
    api.post("/playground", {"message": "Đệm hơi Intex 1m8 x 2m giá bao nhiêu?", "contact_id": contact})
    assert "BỘ NHỚ VỀ KHÁCH" not in fake_llm.calls[-1]["user"]
    assert api.delete(f"/contacts/{contact}/memories").status_code == 200
    assert api.get(f"/contacts/{contact}").json()["memories"] == []


def test_echo_bot_loop_detected(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 107, "loop@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(107, "Bot khác")
    conv = cw.add_conversation(107, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(107, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()
    reply = cw.public_replies(107, conv)[-1]
    send_webhook(app_client, t, cw.message_payload(107, conv, content=reply, kind="outgoing", sender_type="agent_bot"))
    send_webhook(app_client, t, cw.message_payload(107, conv, content=reply))  # bên kia nhại lại y nguyên
    run_jobs()
    with tenant_conn(t["id"]) as c:
        last = rows(c, "SELECT outcome, guard FROM ai_replies ORDER BY id DESC LIMIT 1")[0]
    assert last["outcome"] == "handoff" and "bot" in last["guard"]["reason"]


def test_welcome_template_does_not_take_over_or_block_first_reply(app_client, cw):
    """Tin chào tự động (template, sender_id rỗng) không được coi là nhân viên tiếp quản
    và không được che tin nhắn đầu tiên của khách."""
    api, t, inbox = setup_account(app_client, cw, 115, "welcome@shop.vn", kb_text=KB, mode="auto")
    assert t is not None
    contact = cw.add_contact(115, "Khách mới")
    conv = cw.add_conversation(115, inbox, contact)
    # Chatwoot gửi 2 tin template chào sau khi tạo hội thoại; sender_id rỗng.
    for msg in ("Give the team a way to reach you.", "Get notified by email"):
        p = cw.message_payload(115, conv, content=msg, kind="template", sender_type="user",
                               sender_id=999)
        p["sender"]["id"] = None
        send_webhook(app_client, t, p)
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False
    # Tin đầu tiên của khách phải được trả lời, dù template chào có created_at sau nó.
    send_webhook(app_client, t, cw.message_payload(115, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()
    assert any("450.000" in r or "450,000" in r for r in cw.public_replies(115, conv))


def test_resolved_conversation_resets_takeover(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 108, "res@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(108, "K")
    conv = cw.add_conversation(108, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(108, conv, content="xin chào", kind="outgoing", sender_type="user"))
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is True
    send_webhook(app_client, t, {"event": "conversation_status_changed", "id": conv, "status": "resolved", "account": {"id": 108},
                                 "inbox_id": inbox, "contact_inbox": {"contact_id": contact}})
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False


def test_kb_manage_disable_delete_and_masking(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 109, "kb@shop.vn", kb_text=KB)
    docs = api.get("/kb/documents").json()["documents"]
    assert api.patch(f"/kb/documents/{docs[0]['id']}", {"enabled": False}).status_code == 200
    assert api.get("/kb/search", params={"q": "đệm intex"}).json()["results"] == []
    api.patch(f"/kb/documents/{docs[0]['id']}", {"enabled": True})
    api.post("/kb/text", {"title": "Giá mới", "content": "Đệm hơi Intex 1m5 x 2m - 470.000đ"})
    run_jobs()
    texts = " ".join(s["text"] for s in api.get("/kb/search", params={"q": "đệm hơi intex 1m5 bảng giá"}).json()["results"])
    assert "450.000đ" not in texts and "470.000đ" in texts   # giá cũ trong đoạn tài liệu gốc đã được che
    # Xóa tài liệu mới → giá cũ tự có hiệu lực lại
    new_id = api.get("/kb/documents").json()["documents"][0]["id"]
    assert api.delete(f"/kb/documents/{new_id}").status_code == 200
    prices = [float(p["price"]) for p in api.get("/kb/products").json()["products"] if "1m5" in (p["variant"] or "") and p["status"] == "active"]
    assert prices == [450000.0]
    # Tải trùng tệp → nhận diện bản trùng
    r1 = api.post("/kb/upload", files=[("files", ("a.txt", b"Goi hoi - 50.000d", "text/plain"))])
    r2 = api.post("/kb/upload", files=[("files", ("b.txt", b"Goi hoi - 50.000d", "text/plain"))])
    assert r1.json()["results"][0]["ok"] and r2.json()["results"][0]["duplicate"]
    bad = api.post("/kb/upload", files=[("files", ("x.exe", b"MZ...", "application/octet-stream"))])
    assert bad.json()["results"][0]["ok"] is False


def test_missing_price_flagged_and_confirm(app_client, cw, fake_llm):
    api, t, _ = setup_account(app_client, cw, 110, "miss@shop.vn")
    # Mô hình trả về sản phẩm thiếu giá + giá không khớp văn bản gốc
    orig = fake_llm._task_extract_products
    fake_llm._task_extract_products = lambda user: {"products": [
        {"name": "Ghế hơi lười Intex", "price": None, "confidence": 0.8},
        {"name": "Phao bơi trẻ em", "price": 99000, "confidence": 0.9}], "summary": "x"}
    api.post("/kb/text", {"title": "Mô tả", "content": "Ghế hơi lười Intex màu xanh. Phao bơi trẻ em giá 89.000đ"})
    run_jobs()
    fake_llm._task_extract_products = orig
    probs = {p["name"]: [i["type"] for i in p["issues"]] for p in api.get("/kb/products", params={"status": "issues"}).json()["products"]}
    assert "missing_price" in probs["Ghế hơi lười Intex"] and "price_unverified" in probs["Phao bơi trẻ em"]
    r = api.post("/playground", {"message": "Phao bơi trẻ em giá bao nhiêu?", "mode": "auto"}).json()["current"]
    assert "99.000" not in r["reply"] and "89.000" not in r["reply"]


def test_config_save_history_and_from_text(app_client, cw):
    api, t, _ = setup_account(app_client, cw, 111, "cfg@shop.vn")
    cfg = api.get("/config").json()["config"]
    cfg["assistant_name"] = "Mai"
    assert api.put("/config", cfg).json()["config"]["assistant_name"] == "Mai"
    bad = dict(cfg, default_mode="lung tung")
    assert api.put("/config", bad).status_code == 400
    r = api.post("/config/from-text", {"description": "Trợ lý tên là Hoa, tư vấn bán hàng thân thiện, trả lời ngắn gọn"}).json()
    assert r["config"]["assistant_name"] == "Hoa" and r["config"]["reply_length"] == "short"
    assert len(api.get("/config/history").json()["history"]) >= 2


def test_delete_all_data(app_client, cw):
    api, t, _ = setup_account(app_client, cw, 112, "del@shop.vn", kb_text=KB)
    assert api.post("/delete-data", {"confirm": "sai"}).status_code == 400
    assert api.post("/delete-data", {"confirm": "XOA"}).status_code == 200
    assert api.get("/kb/documents").json()["documents"] == []


def test_human_reply_matching_draft_marks_sent(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 113, "dr@shop.vn", kb_text=KB, mode="approve")
    contact = cw.add_contact(113, "K")
    conv = cw.add_conversation(113, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(113, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()
    d = api.get(f"/conversations/{conv}").json()["drafts"][0]
    assert cw.accounts[113]["conversations"][conv]["status"] == "open"   # mở để nhân viên thấy
    send_webhook(app_client, t, cw.message_payload(113, conv, content=d["content"], kind="outgoing", sender_type="user"))
    assert api.get(f"/conversations/{conv}").json()["drafts"] == []
    with tenant_conn(t["id"]) as c:
        assert rows(c, "SELECT status FROM drafts")[0]["status"] == "sent"
    # Ở chế độ Chờ duyệt, nhân viên trả lời không làm AI ngừng gợi ý
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False


def test_takeover_auto_resume(app_client, cw):
    from datetime import timedelta
    from duyai.ai import pipeline
    api, t, inbox = setup_account(app_client, cw, 114, "rs@shop.vn", kb_text=KB, mode="auto")
    cfg = api.get("/config").json()["config"]
    cfg["handoff"]["resume_after_minutes"] = 30
    api.put("/config", cfg)
    contact = cw.add_contact(114, "K")
    conv = cw.add_conversation(114, inbox, contact)
    long_ago = datetime.now(timezone.utc) - timedelta(hours=2)
    pipeline.upsert_conv_state(t["id"], conv, takeover=True, takeover_at=long_ago, last_human_at=long_ago)
    send_webhook(app_client, t, cw.message_payload(114, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()
    assert "450.000đ" in cw.public_replies(114, conv)[-1]
