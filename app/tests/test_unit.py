"""Kiểm thử đơn vị: đọc số tiền tiếng Việt, lớp chặn, đọc tệp, giờ hoạt động, dữ liệu webhook."""
from __future__ import annotations

import io
import os
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from duyai.ai import guard, hours
from duyai.ai.config_schema import default_config, effective_for_contact
from duyai.chatwoot.events import ConversationEvent, MessageEvent, parse
from duyai.knowledge import extractors, heuristics
from duyai.textutil import claim_numbers, find_money, normalize_name


def test_money_parsing():
    assert find_money("Giá 450.000đ") == [Decimal(450000)]
    assert find_money("chỉ 450k thôi") == [Decimal(450000)]
    assert find_money("1,2 triệu") == [Decimal("1200000.0")]
    assert find_money("2tr5") == [Decimal(2500000)]
    assert find_money("1.250.000 VNĐ") == [Decimal(1250000)]
    assert find_money("mua 3 cái, đệm 3D") == []
    assert claim_numbers("bảo hành 12 tháng, giảm 20%") == {Decimal(12), Decimal(20)}
    assert normalize_name("Đệm hơi INTEX 1m5 x 2m") == "dem hoi intex 1m5 x 2m"


def test_guard_blocks_invented_facts():
    src = ["Đệm hơi Intex 1m8 x 2m | Giá: 520.000đ | Chất liệu: PVC"]
    assert guard.check("Dạ mẫu này giá 520.000đ ạ", trusted_texts=src, customer_texts=[], cfg={}).ok
    r = guard.check("Dạ giá 499.000đ ạ", trusted_texts=src, customer_texts=[], cfg={})
    assert not r.ok and r.issues[0]["type"] == "unsupported_number"
    r = guard.check("Shop đang khuyến mãi freeship toàn quốc ạ", trusted_texts=src, customer_texts=[], cfg={})
    assert not r.ok and any(i["type"] == "ungrounded_topic" for i in r.issues)
    r = guard.check("Sản phẩm được bảo hành 24 tháng", trusted_texts=src, customer_texts=[], cfg={})
    assert not r.ok
    # câu hẹn kiểm tra lại không bị coi là khẳng định
    assert guard.check("Dạ phí giao hàng em kiểm tra lại và báo anh ngay ạ", trusted_texts=src, customer_texts=[], cfg={}).ok
    # chủ đề cấm và thông tin bí mật
    cfg = {"forbidden_topics": "chính trị, tôn giáo", "contact": {"confidential": "giá nhập 300k"}}
    assert not guard.check("Về chính trị thì…", trusted_texts=src, customer_texts=[], cfg=cfg).ok
    assert not guard.check("Giá nhập 300k thôi anh", trusted_texts=src + ["giá nhập 300k"], customer_texts=[], cfg=cfg).ok
    # rò rỉ chỉ dẫn hệ thống
    assert not guard.check("TASK: reply …", trusted_texts=src, customer_texts=[], cfg={}).ok


def test_heuristic_price_list_and_table_mapping():
    prods = heuristics.extract_products_from_text("Đệm hơi Intex 1m5 x 2m - 450.000đ\nBơm điện Bestway: 150k\nGhi chú: giao nhanh")
    assert [(p["variant"], p["price"]) for p in prods] == [("1m5 x 2m", 450000.0), (None, 150000.0)]
    assert prods[1]["brand"] == "Bestway" and prods[0]["category"] == "Đệm / Nệm"
    table = heuristics.products_from_table(["STT", "Tên sản phẩm", "Kích thước", "Giá bán", "Chất liệu", "Bảo hành"],
                                           [[1, "Đệm hơi Intex", "152x203cm", 890000, "PVC", "6 tháng"], [2, "", "", None, "", ""]])
    assert len(table) == 1 and table[0]["price"] == 890000.0 and table[0]["variant"] == "152x203cm"
    assert table[0]["attributes"]["Bảo hành"] == "6 tháng" and table[0]["material"] == "PVC"


def test_extractors_docx_xlsx_pdf_csv():
    import docx
    from openpyxl import Workbook
    d = docx.Document()
    d.add_paragraph("Chính sách đổi trả trong 7 ngày")
    t = d.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Tên sản phẩm", "Giá"
    t.cell(1, 0).text, t.cell(1, 1).text = "Gối hơi", "50.000đ"
    b = io.BytesIO(); d.save(b)
    segs = extractors.extract(extractors.detect_kind("a.docx", b.getvalue()), b.getvalue())
    assert any("đổi trả" in s.text for s in segs) and any(s.table for s in segs)

    wb = Workbook(); ws = wb.active; ws.title = "Giá"
    ws.append(["Bảng giá tháng 12"]); ws.append(["Tên", "Giá bán", "Size"]); ws.append(["Đệm hơi", 450000, "1m5"])
    b = io.BytesIO(); wb.save(b)
    segs = extractors.extract("xlsx", b.getvalue())
    assert segs[0].table["headers"] == ["Tên", "Giá bán", "Size"]
    assert heuristics.products_from_table(segs[0].table["headers"], segs[0].table["rows"])[0]["price"] == 450000.0

    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 200), "white")
    font_path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if not os.path.exists(font_path):
        font_path = "C:/Windows/Fonts/arial.ttf"
    ImageDraw.Draw(img).text((20, 60), "Bơm điện Bestway - 150.000đ", fill="black",
                             font=ImageFont.truetype(font_path, 36))
    b = io.BytesIO(); img.save(b, format="PDF")
    segs = extractors.extract(extractors.detect_kind("scan.pdf", b.getvalue()), b.getvalue())
    assert segs and segs[0].image is not None and "bản quét" in segs[0].source_ref   # PDF scan → đọc bằng ảnh
    assert "150.000" in extractors.ocr(segs[0].image)

    segs = extractors.extract("csv", "Tên;Giá\nGối;50000\n".encode())
    assert segs[0].table["rows"] == [["Gối", "50000"]]


def test_detect_kind_rejects_bad_files():
    import pytest
    with pytest.raises(extractors.UnsupportedFile):
        extractors.detect_kind("virus.exe", b"MZ")
    with pytest.raises(extractors.UnsupportedFile):
        extractors.detect_kind("fake.pdf", b"not a pdf")


def test_hours():
    h = {"enabled": True, "tz": "Asia/Ho_Chi_Minh", "days": {"mon": [["08:00", "17:00"]], "tue": [["20:00", "02:00"]]}}
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    assert hours.within(h, datetime(2026, 12, 7, 9, 0, tzinfo=tz))        # thứ 2
    assert not hours.within(h, datetime(2026, 12, 7, 18, 0, tzinfo=tz))
    assert hours.within(h, datetime(2026, 12, 8, 23, 30, tzinfo=tz))      # qua nửa đêm
    assert hours.within({"enabled": False}, datetime(2026, 12, 7, 3, 0, tzinfo=tz))


def test_parse_webhook_payloads():
    base = {"event": "message_created", "id": 5, "content": "hi", "message_type": "incoming", "private": False,
            "created_at": "2026-12-07T01:02:03Z", "sender": {"id": 9, "name": "Lan", "type": "contact"},
            "account": {"id": 3}, "conversation": {"id": 12, "inbox_id": 4, "status": "pending", "contact_inbox": {"contact_id": 9}}}
    ev = parse(base)
    assert isinstance(ev, MessageEvent) and ev.direction == "in" and ev.contact_id == 9 and ev.conversation_id == 12
    bot = parse({**base, "message_type": "outgoing", "sender": {"id": 1, "type": "agent_bot"}})
    assert bot.direction == "out" and bot.sender_type == "agent_bot"
    assert parse({**base, "message_type": "activity"}) is None
    num = parse({**base, "message_type": 1, "sender": {"id": 2, "type": "user"}})
    assert num.direction == "out" and num.sender_type == "user"
    conv = parse({"event": "conversation_status_changed", "id": 12, "status": "resolved", "account": {"id": 3}, "inbox_id": 4})
    assert isinstance(conv, ConversationEvent) and conv.status == "resolved"


def test_contact_config_merge_cannot_relax_rules():
    acc = default_config()
    acc["forbidden_topics"] = "chính trị"
    eff = effective_for_contact(acc, {"relationship": "family", "ai_enabled": None, "style": "vui", "mode": "auto"})
    assert eff["ai_enabled"] is False            # người thân mặc định không tự trả lời
    assert eff["forbidden_topics"] == "chính trị"  # cấu hình riêng không ghi đè chủ đề cấm
    eff2 = effective_for_contact(acc, {"relationship": "family", "ai_enabled": True})
    assert eff2["ai_enabled"] is True            # bật riêng thì mới trả lời
