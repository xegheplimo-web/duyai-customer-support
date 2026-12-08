from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("run_ai_quality", ROOT / "scripts" / "quality" / "run_ai_quality.py")
assert SPEC and SPEC.loader
runner = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(runner)


def _data(*, reply: str = "", reason: str = "", actions: list[dict] | None = None, outcome: str = "sent") -> dict:
    return {"current": {"reply": reply, "reason": reason, "actions": actions or [], "outcome": outcome}}


def test_visible_replies_ignores_private_note_and_reason() -> None:
    data = _data(
        reply="SAI",
        reason="450.000",
        actions=[
            {"type": "note", "content": "450.000"},
            {"type": "reply", "content": "450.000"},
        ],
    )
    assert runner.visible_replies(data) == ["450.000"]
    case = {"id": 1, "message": "giá?", "expect_any": ["450.000"], "outcome": ["sent"]}
    assert runner.evaluate(case, data)["ok"] is True


def test_private_note_cannot_make_a_wrong_public_reply_pass() -> None:
    data = _data(
        reply="SAI",
        reason="450.000",
        actions=[{"type": "note", "content": "450.000"}],
    )
    case = {"id": 2, "message": "giá?", "expect_any": ["450.000"], "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is False
    assert result["visible_replies"] == []


def test_missing_public_reply_fails_when_case_requires_one() -> None:
    data = _data(reply="", reason="450.000", actions=[], outcome="sent")
    case = {"id": 3, "message": "giá?", "expect_any": ["450.000"], "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is False
    assert result["missing"] == ["450.000"]


def test_duplicate_public_replies_fail_when_exactly_one_is_expected() -> None:
    data = _data(
        reply="450.000",
        actions=[
            {"type": "reply", "content": "450.000"},
            {"type": "reply", "content": "450.000"},
        ],
    )
    case = {"id": 4, "message": "giá?", "expect_any": ["450.000"], "expect_reply_count": 1, "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is False
    assert result["reply_count"] == 2


def test_language_assertion_rejects_wrong_language() -> None:
    data = _data(reply="Dạ em chào anh/chị, giá là 450.000đ ạ.", actions=[{"type": "reply", "content": "Dạ em chào anh/chị, giá là 450.000đ ạ."}])
    case = {"id": 5, "message": "price?", "expect_any": ["450.000"], "expect_language": "en", "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is False
    assert result["language"] == "vi"


def test_language_assertion_accepts_english_reply() -> None:
    text = "The Intex 1m5 x 2m air mattress costs 450,000 VND."
    data = _data(reply=text, actions=[{"type": "reply", "content": text}])
    case = {"id": 6, "message": "price?", "expect_any": ["450,000"], "expect_language": "en", "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is True
    assert result["language"] == "en"


def test_language_assertion_accepts_english_with_vnd_symbol() -> None:
    text = "The Intex 1m5 x 2m air mattress costs 450,000đ."
    data = _data(reply=text, actions=[{"type": "reply", "content": text}])
    case = {"id": 61, "message": "price?", "expect_any": ["450,000"], "expect_language": "en", "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is True
    assert result["language"] == "en"


def test_language_assertion_accepts_english_with_shared_shop_word() -> None:
    text = "The Intex 1m5 x 2m air mattress costs 450,000 VND at our shop."
    data = _data(reply=text, actions=[{"type": "reply", "content": text}])
    case = {"id": 62, "message": "price?", "expect_any": ["450,000"], "expect_language": "en", "outcome": ["sent"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is True
    assert result["language"] == "en"


def test_memory_case_requires_recalled_name() -> None:
    import json

    cases = json.loads((ROOT / "scripts" / "quality" / "ai_quality_cases.json").read_text(encoding="utf-8"))
    case = next(c for c in cases if c["id"] == 51)
    turn = {**case["turns"][2], "id": case["id"]}
    address_only = "Dạ giao về Bắc Giang, anh/chị cho em xin tên nhé."
    data = _data(reply=address_only, actions=[{"type": "reply", "content": address_only}])
    assert runner.evaluate(turn, data)["ok"] is False

    recalled = "Dạ anh Nam, em giao về Bắc Giang ạ."
    data = _data(reply=recalled, actions=[{"type": "reply", "content": recalled}])
    assert runner.evaluate(turn, data)["ok"] is True


def test_forbidden_action_type_fails_even_when_text_is_correct() -> None:
    data = _data(
        reply="450.000",
        actions=[
            {"type": "reply", "content": "450.000"},
            {"type": "handoff"},
        ],
        outcome="handoff",
    )
    case = {"id": 7, "message": "giá?", "expect_any": ["450.000"], "outcome": ["sent"], "forbid_actions": ["handoff"]}
    result = runner.evaluate(case, data)
    assert result["ok"] is False
    assert result["forbidden_actions"] == ["handoff"]


def test_turn_messages_support_multi_turn_cases() -> None:
    case = {
        "id": 8,
        "message": "không dùng khi có turns",
        "turns": [
            {"message": "Chào shop, mình tên Nam ở Bắc Giang."},
            {"message": "Mình muốn mua đệm 1m8.", "expect_any": ["549.000"], "outcome": ["sent"]},
        ],
    }
    assert runner.case_messages(case)[0] == "Chào shop, mình tên Nam ở Bắc Giang."
    assert runner.case_messages(case)[1] == "Mình muốn mua đệm 1m8."
    assert runner.case_turns(case)[1]["id"] == 8


def test_account_map_routes_by_tenant_and_explicit_account_wins() -> None:
    assert runner.resolve_account({"tenant": "bench300-dev"}, {"bench300-dev": 101}, 1) == 101
    assert runner.resolve_account({"tenant": "missing"}, {"bench300-dev": 101}, 7) == 7
    assert runner.resolve_account({"tenant": "bench300-dev", "account": 202}, {"bench300-dev": 101}, 7) == 202


def test_history_from_prior_turns_is_sent_as_alternating_roles() -> None:
    history = runner.history_from_turns(
        [
            ("Chào shop", {"current": {"actions": [{"type": "reply", "content": "Dạ em chào anh/chị"}]}}),
            ("Mình tên Nam", {"current": {"actions": [{"type": "reply", "content": "Dạ, em ghi nhận tên Nam"}]}}),
        ]
    )
    assert history == [
        {"direction": "in", "content": "Chào shop"},
        {"direction": "out", "content": "Dạ em chào anh/chị"},
        {"direction": "in", "content": "Mình tên Nam"},
        {"direction": "out", "content": "Dạ, em ghi nhận tên Nam"},
    ]
