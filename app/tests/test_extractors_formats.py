"""Định dạng tài liệu ngoài: PPTX/HTML được đọc an toàn, không thêm dependency."""
from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from duyai.knowledge import extractors

EXTERNAL_ROOT = Path(os.environ.get("DUYAI_EXTERNAL_DATA_DIR", "F:/duyai-ai-testdata/external"))
PPTX_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _pptx(xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/slides/slide1.xml", xml)
        z.writestr("ppt/slides/slide2.xml", '<p:sld xmlns:p="p" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>Trang 2</a:t></p:sld>')
    return buf.getvalue()


def test_html_extracts_visible_text_and_skips_scripts() -> None:
    data = b'<html><head><title>Bang gia</title><style>.x{}</style></head><body><h1>Bang gia</h1><script>alert(1)</script><p>Dem 1m8: 549.000d</p></body></html>'
    assert extractors.detect_kind("bang-gia.html", data) == "html"
    segs = extractors.extract("html", data)
    assert segs and "549.000" in segs[0].text
    assert "Bang gia" in segs[0].text
    assert "alert" not in segs[0].text


def test_pptx_reads_slide_text_without_python_pptx() -> None:
    data = _pptx('<p:sld xmlns:p="p" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:t>Chinh sach doi tra</a:t><a:t>30 ngay</a:t></p:sld>')
    assert extractors.detect_kind("chinh-sach.pptx", data) == "pptx"
    segs = extractors.extract("pptx", data)
    assert len(segs) == 2
    assert "Chinh sach doi tra" in segs[0].text
    assert "Trang 2" in segs[1].text


def test_pptx_rejects_wrong_magic_and_unsafe_xml() -> None:
    with pytest.raises(extractors.UnsupportedFile):
        extractors.detect_kind("fake.pptx", b"not a zip")
    data = _pptx('<!DOCTYPE x [<!ENTITY y "z">]><a:t>&y;</a:t>')
    with pytest.raises(extractors.UnsupportedFile):
        extractors.extract("pptx", data)


def test_pptx_rejects_path_traversal_entry() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("../evil.xml", b"<x/>")
        z.writestr("ppt/slides/slide1.xml", f'<a:t xmlns:a="{PPTX_NS}">ok</a:t>')
    with pytest.raises(extractors.UnsupportedFile):
        extractors.extract("pptx", buf.getvalue())


def test_pptx_rejects_entry_flood_and_oversized_slide() -> None:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/slides/slide1.xml", f'<a:t xmlns:a="{PPTX_NS}">ok</a:t>')
        for i in range(extractors.MAX_PPTX_ENTRIES):
            z.writestr(f"junk/{i}.txt", b"")
    with pytest.raises(extractors.UnsupportedFile):
        extractors.extract("pptx", buf.getvalue())

    huge = _pptx("x" * (extractors.MAX_PPTX_SLIDE_XML + 1))
    with pytest.raises(extractors.UnsupportedFile):
        extractors.extract("pptx", huge)


def test_html_ignores_script_and_style_text() -> None:
    data = (
        '<html><head><style>SECRET_CSS</style></head><body>'
        '<script>SECRET_JS</script><p>Nội dung công khai</p></body></html>'
    ).encode()
    segments = extractors.extract("html", data)
    text = " ".join(s.text for s in segments)
    assert "Nội dung công khai" in text
    assert "SECRET_CSS" not in text and "SECRET_JS" not in text


@pytest.mark.skipif(
    not (EXTERNAL_ROOT / "vn-enterprise-rag-bench300" / "docs").exists(),
    reason="chưa tải dữ liệu ngoài",
)
def test_real_bench300_documents_cover_pdf_docx_xlsx_pptx_html_and_scan() -> None:
    """Kiểm tra parser trên tệp thật, không chỉ fixture synthetic."""
    base = EXTERNAL_ROOT / "vn-enterprise-rag-bench300" / "docs"
    files = {
        "L01_NovaERP_HuongDan_TaiChinh_KeToan_v4.2.pdf": "pdf",
        "L02_NovaHRM_TaiLieu_NhanSu_TienLuong_v3.1.docx": "docx",
        "L05_NovaWiki_BanHang_CRM_XuatKhongGian.html": "html",
        "L06_SoChiTiet_DoanhSo_CongNo_2024-2026.xlsx": "xlsx",
        "L110_SoTay_BanLe_POS_Showroom_v1.0_BanIn_Scan.pdf": "pdf",
        "L114_DaoTao_TienLuong_TrungDong_NovaHRM.pptx": "pptx",
    }
    for name, expected_kind in files.items():
        data = (base / name).read_bytes()
        kind = extractors.detect_kind(name, data)
        assert kind == expected_kind, name
        segments = extractors.extract(kind, data)
        assert segments, name
        assert any(seg.text.strip() or seg.image for seg in segments), name
