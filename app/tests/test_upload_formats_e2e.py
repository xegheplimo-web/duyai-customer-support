"""Upload E2E cho 5 định dạng: endpoint thật → parser → chunk → index → search."""
from __future__ import annotations

import io
import zipfile

from docx import Document
from openpyxl import Workbook

from .conftest import run_jobs, setup_account

PPTX_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _pdf(text: str) -> bytes:
    """PDF 1 trang tối giản, đủ để pypdf trích xuất text."""
    stream = f"BT /F1 18 Tf 72 700 Td ({text}) Tj ET".encode("latin-1")
    objs = [
        b"<</Type/Catalog/Pages 2 0 R>>",
        b"<</Type/Pages/Kids[3 0 R]/Count 1>>",
        b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 612 792]/Contents 4 0 R/Resources<</Font<</F1 5 0 R>>>>>>",
        b"<</Length " + str(len(stream)).encode() + b">>stream\n" + stream + b"\nendstream",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica>>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + obj + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode()
    out += b"0000000000 65535 f \n"
    for off in offsets[1:]:
        out += f"{off:010d} 00000 n \n".encode()
    out += f"trailer\n<</Size {len(objs) + 1}/Root 1 0 R>>\nstartxref\n{xref}\n%%EOF\n".encode()
    return bytes(out)


def _docx(text: str) -> bytes:
    d = Document()
    d.add_heading("Chính sách kiểm thử", level=1)
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _xlsx(text: str) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Chính sách"
    ws.append(["Mã", "Nội dung"])
    ws.append(["E2E", text])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _pptx(text: str) -> bytes:
    slide = (
        f'<?xml version="1.0" encoding="UTF-8"?>'
        f'<p:sld xmlns:a="{PPTX_NS}" xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main">'
        f"<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r><a:t>{text}</a:t></a:r></a:p>"
        f"</p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("ppt/slides/slide1.xml", slide)
    return buf.getvalue()


def _html(text: str) -> bytes:
    return (
        "<!doctype html><html><head><style>body{display:none}</style></head><body>"
        f"<h1>{text}</h1><script>KHONG_DUOC_LAY_SCRIPT</script><p>Nội dung công khai.</p>"
        "</body></html>"
    ).encode()


CASES = [
    ("E2E-PDF-001", "chinh-sach.pdf", "application/pdf", _pdf("E2E-PDF-001 refund policy within 30 days for all orders")),
    ("E2E-DOCX-002", "chinh-sach.docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", _docx("E2E-DOCX-002 hoàn tiền trong 7 ngày")),
    ("E2E-XLSX-003", "bang-gia.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _xlsx("E2E-XLSX-003 bảng giá niêm yết")),
    ("E2E-PPTX-004", "dao-tao.pptx", "application/vnd.openxmlformats-officedocument.presentationml.presentation", _pptx("E2E-PPTX-004 quy trình đào tạo")),
    ("E2E-HTML-005", "huong-dan.html", "text/html", _html("E2E-HTML-005 hướng dẫn sử dụng")),
]


def test_upload_all_five_formats_and_retrieve_evidence(app_client, cw) -> None:
    api, _tenant, _inbox = setup_account(app_client, cw, 41, "formats@shop.vn")

    uploaded: dict[str, int] = {}
    for token, name, mime, data in CASES:
        r = api.post("/kb/upload", files=[("files", (name, data, mime))], data={"prefer_newer": "true"})
        assert r.status_code == 200, r.text
        result = r.json()["results"][0]
        assert result["ok"] is True, result
        uploaded[token] = result["id"]

    run_jobs()
    docs = {d["id"]: d for d in api.get("/kb/documents").json()["documents"]}
    assert set(uploaded.values()) <= set(docs), docs
    assert all(docs[doc_id]["status"] == "ready" for doc_id in uploaded.values()), docs

    for token, _name, _mime, _data in CASES:
        results = api.get("/kb/search", params={"q": token}).json()["results"]
        assert results, token
        hit = next(r for r in results if r["document_id"] == uploaded[token])
        assert token in hit["text"]
        assert hit["source_ref"], hit
        if token == "E2E-HTML-005":
            assert all("KHONG_DUOC_LAY_SCRIPT" not in r["text"] for r in results)


def test_uploaded_documents_are_isolated_between_tenants(app_client, cw) -> None:
    from duyai.web.app import create_app
    from fastapi.testclient import TestClient

    api1, _t1, _i1 = setup_account(app_client, cw, 42, "formats-a@shop.vn")
    with TestClient(create_app(), base_url="http://testserver") as second_client:
        api2, _t2, _i2 = setup_account(second_client, cw, 43, "formats-b@shop.vn")
        token, name, mime, data = CASES[0]
        r = api1.post("/kb/upload", files=[("files", (name, data, mime))])
        assert r.json()["results"][0]["ok"] is True, r.text
        run_jobs()

        assert api1.get("/kb/search", params={"q": token}).json()["results"]
        assert api2.get("/kb/search", params={"q": token}).json()["results"] == []
