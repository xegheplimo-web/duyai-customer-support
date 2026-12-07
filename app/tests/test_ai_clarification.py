"""Hành vi hỏi làm rõ khi khách dùng đại từ mơ hồ chưa có ngữ cảnh."""
from __future__ import annotations

from duyai.ai import pipeline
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


def test_service_only_empty_catalog_does_not_ask_product_clarification(app_client, cw, fake_llm, monkeypatch):
    api, t, inbox = setup_account(app_client, cw, 124, "service-only@shop.vn", kb_text=KB, mode="auto")
    fake_llm.hallucinate = True
    monkeypatch.setattr(pipeline, "_known_product_catalog", lambda tenant_id: [])
    question = "Cái đó giá bao nhiêu?"

    assert pipeline._referent_needs_clarification(t["id"], question, [], [{"content": question}], False) is False

    contact = cw.add_contact(124, "Khách của shop dịch vụ")
    conv = cw.add_conversation(124, inbox, contact)
    send_webhook(app_client, t, cw.message_payload(124, conv, content=question))
    run_jobs()

    replies = cw.public_replies(124, conv)
    assert len(replies) == 1
    low = replies[0].casefold()
    assert "sản phẩm nào" not in low
    assert "which product" not in low


def test_english_ambiguous_referent_asks_english_product_clarification(app_client, cw, fake_llm):
    api, t, inbox = setup_account(app_client, cw, 125, "english@shop.vn", kb_text=KB, mode="auto")
    fake_llm.hallucinate = True  # câu làm rõ phải được tạo deterministic, không do mô hình tự chọn
    contact = cw.add_contact(125, "English customer")
    conv = cw.add_conversation(125, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(125, conv, content="How much is this one?"))
    run_jobs()

    replies = cw.public_replies(125, conv)
    assert len(replies) == 1
    reply = replies[0]
    low = reply.casefold()
    assert "which product" in low
    assert "sản phẩm nào" not in low
    assert "intex" not in low
    assert "staff" not in low and "human" not in low and "chuyển cho nhân viên" not in low
    assert "450" not in reply and "520" not in reply and "999" not in reply
    assert cw.accounts[125]["conversations"][conv]["status"] == "pending"
    assert api.get(f"/conversations/{conv}").json()["state"]["takeover"] is False


def test_configured_english_clarification_reply_even_for_vietnamese_question():
    reply = pipeline._referent_clarification_reply({"language": "en"}, "Cái đó giá bao nhiêu?")
    low = reply.casefold()
    assert "which product" in low
    assert "sản phẩm nào" not in low
    assert "450" not in reply and "520" not in reply and "999" not in reply


def test_explicit_variant_disambiguates_same_product_name(app_client, cw):
    api, t, inbox = setup_account(app_client, cw, 126, "variant@shop.vn", kb_text=KB, mode="auto")
    contact = cw.add_contact(126, "Khách chọn size")
    conv = cw.add_conversation(126, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(126, conv, content="Đệm hơi Intex 1m5 x 2m, cái này giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(126, conv)
    assert len(replies) == 1
    assert "450.000đ" in replies[0]
    assert "sản phẩm nào" not in replies[0].casefold()


def test_explicit_unknown_product_with_referent_hands_off(app_client, cw, fake_llm):
    api, t, inbox = setup_account(app_client, cw, 127, "unknown-referent@shop.vn", kb_text=KB, mode="auto")
    fake_llm.hallucinate = True
    contact = cw.add_contact(127, "Khách hỏi lều")
    conv = cw.add_conversation(127, inbox, contact)

    send_webhook(app_client, t, cw.message_payload(127, conv, content="Lều cắm trại 4 người, mẫu này giá bao nhiêu?"))
    run_jobs()

    replies = cw.public_replies(127, conv)
    assert len(replies) == 1
    low = replies[0].casefold()
    assert "chuyển cho nhân viên" in low
    assert "sản phẩm nào" not in low


def test_color_word_is_not_an_ambiguous_referent() -> None:
    text = "Áo khoác màu đỏ giá bao nhiêu?"
    assert pipeline._contains_ambiguous_referent(text) is False
    assert "màu đỏ" in pipeline._strip_ambiguous_referents(text)


def test_matching_known_products_narrows_by_variant() -> None:
    products = [
        {"id": 1, "name": "Đệm hơi Intex", "variant": "1m5 x 2m"},
        {"id": 2, "name": "Đệm hơi Intex", "variant": "1m8 x 2m"},
    ]
    matches = pipeline._matching_known_products(products, "Đệm hơi Intex 1m5 x 2m, cái này giá bao nhiêu?")
    assert set(matches) == {1}
