"""Hồi quy cho ngữ cảnh hội thoại và chống chặn nhầm giá cũ (AI-03)."""
from __future__ import annotations

from decimal import Decimal

from duyai.ai import guard, pipeline
from duyai.ai.config_schema import default_config
from duyai.knowledge.search import _mask_stale


def _cfg() -> dict:
    cfg = default_config()
    cfg["business_info"] = "Cửa hàng DuyAI, hotline 0909 000 111."
    return cfg


def _msg(content: str, direction: str = "in", mid: int = 1) -> dict:
    return {
        "chatwoot_message_id": mid,
        "direction": direction,
        "sender_type": "contact" if direction == "in" else "agent_bot",
        "content": content,
        "attachments": [],
    }


def test_exclude_batch_compares_message_ids_not_dict_shapes() -> None:
    history = [_msg("câu cũ", mid=1), _msg("câu hiện tại", mid=2)]
    batch = [{"chatwoot_message_id": 2, "content": "câu hiện tại", "attachments": [], "extra": "db-only"}]

    kept = pipeline._exclude_batch(history, batch)

    assert [m["content"] for m in kept] == ["câu cũ"]


def test_customer_facts_use_latest_value_for_each_label() -> None:
    history = [
        _msg("Tôi tên Nam, ở Bắc Giang.", mid=1),
        _msg("Mình đang ở Hà Nội.", mid=2),
    ]

    facts = pipeline._explicit_customer_facts(history)

    assert ("Khu vực/địa chỉ", "Hà Nội") in facts
    assert all("Bắc Giang" not in value for _, value in facts)


def test_prompt_requires_unknown_policy_handoff() -> None:
    messages = pipeline.build_prompt(_cfg(), [], [], [], "", "Shop có thanh toán khi nhận hàng không?")

    system = messages[0]["content"]
    assert "chưa được ghi rõ" in system
    assert "không suy đoán" in system


def test_build_prompt_pins_explicit_name_and_location() -> None:
    history = [_msg("Tôi tên Nam, ở Bắc Giang.", mid=1)]

    messages = pipeline.build_prompt(_cfg(), [], [], history, "", "Tôi tên gì và ở đâu?")

    user = messages[1]["content"]
    assert "THÔNG TIN KHÁCH ĐÃ CUNG CẤP" in user
    assert "Nam" in user and "Bắc Giang" in user


def test_build_prompt_instructs_not_to_repeat_greeting() -> None:
    history = [_msg("Chào shop", mid=1), _msg("Dạ em chào anh/chị ạ.", "out", mid=2)]

    messages = pipeline.build_prompt(_cfg(), [], [], history, "", "Đệm 1m5 giá bao nhiêu?")

    assert "KHÔNG chào lại" in messages[0]["content"]


def test_build_prompt_forces_english_for_english_question() -> None:
    messages = pipeline.build_prompt(_cfg(), [], [], [], "", "How much is the Intex 1m5 x 2m air mattress?")

    system = messages[0]["content"]
    assert "Ngôn ngữ bắt buộc" in system and "English" in system


def test_mask_stale_does_not_reuse_the_unconfirmed_signal() -> None:
    masked = _mask_stale("Đệm hơi Intex 1m8 x 2m - 520.000đ", {Decimal(520000)})

    assert "520.000" not in masked
    assert "CHƯA XÁC NHẬN" not in masked
    assert "ĐÃ BỊ THAY THẾ" in masked


def test_guard_allows_customer_old_price_when_reply_corrects_it() -> None:
    result = guard.check(
        "Giá hiện tại là 549.000đ ạ; 520.000đ là giá cũ, chưa cập nhật ạ.",
        trusted_texts=["Đệm hơi Intex 1m8 x 2m | Giá: 549.000đ"],
        customer_texts=["Giá đệm 1m8 có phải 520k không?"],
        cfg={},
    )

    assert result.ok, result.issues


def test_guard_allows_customer_old_price_when_reply_calls_it_old_information() -> None:
    result = guard.check(
        "Giá hiện tại là 549.000đ ạ. Giá 520.000đ anh/chị tham khảo có thể là thông tin cũ hoặc từ nguồn khác ạ.",
        trusted_texts=["Đệm hơi Intex 1m8 x 2m | Giá: 549.000đ"],
        customer_texts=["Giá đệm 1m8 hiện tại là bao nhiêu? Có phải 520k không?"],
        cfg={},
    )

    assert result.ok, result.issues


def test_guard_still_blocks_customer_price_asserted_as_current() -> None:
    result = guard.check(
        "Giá hiện tại là 520.000đ ạ.",
        trusted_texts=["Đệm hơi Intex 1m8 x 2m | Giá: 549.000đ"],
        customer_texts=["Giá đệm 1m8 có phải 520k không?"],
        cfg={},
    )

    assert not result.ok and any(i["type"] == "unsupported_number" for i in result.issues)


def test_guard_rejects_wrong_current_price_in_corrective_sentence() -> None:
    result = guard.check(
        "Giá hiện tại là 520.000đ, không phải 549.000đ ạ.",
        trusted_texts=["Đệm hơi Intex 1m8 x 2m | Giá: 549.000đ"],
        customer_texts=["Có phải 520k không?"],
        cfg={},
    )

    assert not result.ok and any(i["type"] == "unsupported_number" for i in result.issues)


def test_guard_rejects_old_price_reasserted_as_current_later() -> None:
    result = guard.check(
        "520.000đ là giá cũ, chưa cập nhật. Giá hiện tại là 520.000đ ạ.",
        trusted_texts=["Đệm hơi Intex 1m8 x 2m | Giá: 549.000đ"],
        customer_texts=["Có phải 520k không?"],
        cfg={},
    )

    assert not result.ok and any(i["type"] == "unsupported_number" for i in result.issues)


def test_language_hint_english_question_with_vietnamese_place_name() -> None:
    assert pipeline._language_hint("How much is delivery to Đà Nẵng?") == "en"


def test_language_hint_vietnamese_question_with_english_product_name() -> None:
    assert pipeline._language_hint("Đệm hơi Intex 1m5 x 2m giá bao nhiêu?") == "vi"
