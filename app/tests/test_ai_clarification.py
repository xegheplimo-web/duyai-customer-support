"""Hành vi hỏi làm rõ khi khách dùng đại từ mơ hồ chưa có ngữ cảnh."""
from __future__ import annotations

from duyai.db import rows, tenant_conn

from .conftest import run_jobs, send_webhook, setup_account

KB = "Đệm hơi Intex 1m5 x 2m - 450.000đ\nĐệm hơi Intex 1m8 x 2m - 520.000đ"


def test_ambiguous_referent_without_context_asks_public_clarification(app_client, cw, fake_llm):
    api, t, inbox = setup_account(app_client, cw, 120, "clarify@shop.vn", kb_text=KB, mode="auto")
    fake_llm.hallucinate = True  # hành vi đúng không được phụ thuộc vào lựa chọn của mô hình
    contact = cw.add_contact(120, "Khách mơ hồ")
    conv = cw.add_conversation(120, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(120, conv, content="Cái đó giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(120, conv)
    assert len(replies) == 1
    reply = replies[0]
    low = reply.casefold()
    assert "sản phẩm nào" in low
    assert "chuyển cho nhân viên" not in low
    assert "450" not in reply and "520" not in reply and "999" not in reply
    assert cw.accounts[120]["conversations"][conv]["status"] == "pending"  # vẫn do AI giữ, không mở cho nhân viên
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False
    notes = " ".join(c.body["content"] for c in cw.sent(120, conv, private=True))
    assert "chuyển hội thoại" not in notes.casefold()
    with tenant_conn(t["id"]) as c:
        saved = rows(c, "SELECT outcome, content, guard FROM ai_replies WHERE conversation_id = :c", c=conv)[0]
    assert saved["outcome"] == "sent"
    assert saved["content"] == reply
    assert saved["guard"]["ok"] is True


def test_known_product_price_answer_unchanged(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 121, "known@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(121, "Khách hỏi rõ")
    conv = cw.add_conversation(121, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(121, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(121, conv)
    assert len(replies) == 1
    assert "450.000đ" in replies[0]
    assert "chuyển cho nhân viên" not in replies[0].casefold()
    assert cw.accounts[121]["conversations"][conv]["status"] == "pending"
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False
    with tenant_conn(t["id"]) as c:
        saved = rows(c, "SELECT outcome, guard FROM ai_replies WHERE conversation_id = :c", c=conv)[0]
    assert saved["outcome"] == "sent"
    assert saved["guard"]["ok"] is True


def test_explicit_product_missing_from_kb_still_hands_off(app_client, cw, fake_llm):
    api, t, inbox = setup_account(app_client, cw, 122, "missing@shop.vn", kb_text=KB, mode="auto")
    fake_llm.hallucinate = True  # nếu mô hình bịa thì lớp guard vẫn phải giữ hành vi chuyển người thật
    contact = cw.add_contact(122, "Khách hỏi sản phẩm lạ")
    conv = cw.add_conversation(122, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(122, conv, content="Lều cắm trại 4 người giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(122, conv)
    assert len(replies) == 1
    low = replies[0].casefold()
    assert "chuyển cho nhân viên" in low
    assert "sản phẩm nào" not in low
    assert "999" not in replies[0] and "450" not in replies[0] and "520" not in replies[0]
    assert cw.accounts[122]["conversations"][conv]["status"] == "open"
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is True
    notes = " ".join(c.body["content"] for c in cw.sent(122, conv, private=True))
    assert "chuyển hội thoại" in notes.casefold()
    with tenant_conn(t["id"]) as c:
        saved = rows(c, "SELECT outcome FROM ai_replies WHERE conversation_id = :c", c=conv)[0]
    assert saved["outcome"] == "handoff"


def test_known_product_price_answer_unchanged(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 121, "known@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(121, "Khách hỏi rõ")
    conv = cw.add_conversation(121, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(121, conv, content="Đệm hơi Intex 1m5 x 2m giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(121, conv)
    assert len(replies) == 1 and "450.000đ" in replies[0]
    assert "sản phẩm nào" not in replies[0].casefold()
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False
    with tenant_conn(t["id"]) as c:
        assert rows(c, "SELECT outcome FROM ai_replies WHERE conversation_id = :c", c=conv)[0]["outcome"] == "sent"


def test_missing_kb_product_handoff_unchanged(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 122, "missing@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(122, "Khách hỏi sản phẩm lạ")
    conv = cw.add_conversation(122, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(122, conv, content="Lều cắm trại 4 người giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(122, conv)
    assert len(replies) == 1
    assert "chuyển cho nhân viên" in replies[0].casefold()
    assert "sản phẩm nào" not in replies[0].casefold()
    assert cw.accounts[122]["conversations"][conv]["status"] == "open"
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is True
    with tenant_conn(t["id"]) as c:
        assert rows(c, "SELECT outcome FROM ai_replies WHERE conversation_id = :c", c=conv)[0]["outcome"] == "handoff"


def test_handoff_keyword_wins_over_ambiguous_referent_clarification(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 123, "keyword@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(123, "Khách bức xúc")
    conv = cw.add_conversation(123, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(123, conv, content="Cái đó quá tệ, cho tôi gặp nhân viên"))
    run_jobs()

    replies = cw.public_replies(123, conv)
    assert len(replies) == 1
    assert "chuyển cho nhân viên" in replies[0].casefold()
    assert "sản phẩm nào" not in replies[0].casefold()
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is True
    with tenant_conn(t["id"]) as c:
        assert rows(c, "SELECT outcome FROM ai_replies WHERE conversation_id = :c", c=conv)[0]["outcome"] == "handoff"
