"""Đọc nội dung từ tệp: ảnh, PDF, Word, Excel/CSV, TXT. Trả về các đoạn (segment) kèm vị trí nguồn."""
from __future__ import annotations

import csv
import io
import logging
import re
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps

log = logging.getLogger("duyai.extract")

EXT_KIND = {
    ".png": "image", ".jpg": "image", ".jpeg": "image", ".webp": "image", ".gif": "image", ".bmp": "image",
    ".pdf": "pdf", ".docx": "docx", ".xlsx": "xlsx", ".xlsm": "xlsx", ".pptx": "pptx",
    ".html": "html", ".htm": "html", ".csv": "csv", ".txt": "txt", ".md": "txt",
}
MAGIC = {
    "pdf": [b"%PDF"],
    "docx": [b"PK\x03\x04"],
    "xlsx": [b"PK\x03\x04"],
    "pptx": [b"PK\x03\x04"],
    "image": [b"\x89PNG", b"\xff\xd8\xff", b"RIFF", b"GIF8", b"BM"],
}

# PPTX do người dùng tải lên: chặn zip bomb/resource exhaustion trước khi giải nén.
MAX_PPTX_ENTRIES = 2_000
MAX_PPTX_UNCOMPRESSED = 200 * 1024 * 1024
MAX_PPTX_SLIDE_XML = 5 * 1024 * 1024


def _unsafe_zip_name(name: str) -> bool:
    normalized = name.replace("\\", "/")
    return normalized.startswith("/") or ".." in normalized.split("/") or bool(re.match(r"^[A-Za-z]:", normalized))


class UnsupportedFile(ValueError):
    pass


@dataclass
class Segment:
    text: str = ""
    source_ref: str = ""
    image: bytes | None = None             # ảnh cần đọc bằng vision/OCR
    image_mime: str = "image/png"
    table: dict[str, Any] | None = None    # {"headers": [...], "rows": [[...]], "sheet": "..."}
    meta: dict[str, Any] = field(default_factory=dict)


def detect_kind(filename: str, data: bytes) -> str:
    ext = Path(filename or "").suffix.lower()
    kind = EXT_KIND.get(ext)
    if not kind:
        raise UnsupportedFile(f"Không hỗ trợ định dạng {ext or '(không có đuôi)'}. Hỗ trợ: ảnh, PDF, Word (.docx), Excel (.xlsx), PowerPoint (.pptx), HTML, CSV, TXT.")
    sigs = MAGIC.get(kind)
    if sigs and not any(data.startswith(s) for s in sigs):
        raise UnsupportedFile("Nội dung tệp không khớp với đuôi tệp (tệp hỏng hoặc bị đổi tên).")
    if kind in ("txt", "csv") and b"\x00" in data[:4096]:
        raise UnsupportedFile("Tệp văn bản chứa dữ liệu nhị phân.")
    return kind


def decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1258", "cp1252"):
        try:
            t = data.decode(enc)
            if enc == "utf-16" and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
                continue
            return t
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def normalize_image(data: bytes, max_side: int = 2000) -> bytes:
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    if max(img.size) > max_side:
        img.thumbnail((max_side, max_side))
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=True)
    return out.getvalue()


def extract(kind: str, data: bytes) -> list[Segment]:
    if kind == "image":
        return [Segment(image=normalize_image(data), source_ref="ảnh")]
    if kind in ("txt", "text"):
        return _paragraph_segments(decode_text(data))
    if kind == "csv":
        return _csv(data)
    if kind == "docx":
        return _docx(data)
    if kind == "xlsx":
        return _xlsx(data)
    if kind == "pptx":
        return _pptx(data)
    if kind == "html":
        return _html(data)
    if kind == "pdf":
        return _pdf(data)
    raise UnsupportedFile(kind)


def _paragraph_segments(text: str, prefix: str = "") -> list[Segment]:
    text = text.replace("\r\n", "\n").strip()
    if not text:
        return []
    return [Segment(text=text, source_ref=prefix or "văn bản")]


def _csv(data: bytes) -> list[Segment]:
    text = decode_text(data)
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    all_rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    if not all_rows:
        return []
    return [_table_segment(all_rows[0], all_rows[1:], "CSV")]


def _table_segment(headers: list[Any], body: list[list[Any]], sheet: str) -> Segment:
    headers = [str(h).strip() if h is not None else "" for h in headers]
    lines = []
    for r_idx, r in enumerate(body, start=2):
        cells = [f"{headers[i] or f'Cột {i + 1}'}: {v}" for i, v in enumerate(r) if i < len(headers) and v not in (None, "")]
        if cells:
            lines.append(f"[dòng {r_idx}] " + "; ".join(cells))
    return Segment(text="\n".join(lines), source_ref=sheet, table={"headers": headers, "rows": body, "sheet": sheet})


def _xlsx(data: bytes) -> list[Segment]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    segs: list[Segment] = []
    for ws in wb.worksheets:
        rows = [list(r) for r in ws.iter_rows(values_only=True)]
        rows = [r for r in rows if any(v not in (None, "") for v in r)]
        if not rows:
            continue
        # dòng tiêu đề = dòng đầu tiên có ít nhất 2 ô chữ
        h_idx = next((i for i, r in enumerate(rows[:10]) if sum(isinstance(v, str) and v.strip() != "" for v in r) >= 2), 0)
        segs.append(_table_segment(rows[h_idx], rows[h_idx + 1:], f"Sheet {ws.title}"))
    wb.close()
    return segs


def _docx(data: bytes) -> list[Segment]:
    import docx

    d = docx.Document(io.BytesIO(data))
    paras = [p.text.strip() for p in d.paragraphs if p.text.strip()]
    segs = _paragraph_segments("\n".join(paras), "Word")
    for t_idx, table in enumerate(d.tables, start=1):
        rows = [[c.text.strip() for c in r.cells] for r in table.rows]
        rows = [r for r in rows if any(rows)]
        if len(rows) >= 2:
            segs.append(_table_segment(rows[0], rows[1:], f"Bảng {t_idx}"))
    return segs


def _pptx(data: bytes) -> list[Segment]:
    """Đọc text từ PPTX bằng zip+XML (không cần thêm dependency python-pptx)."""
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UnsupportedFile("Tệp PowerPoint hỏng hoặc không phải .pptx.") from exc
    try:
        infos = archive.infolist()
        if len(infos) > MAX_PPTX_ENTRIES:
            raise UnsupportedFile("Tệp PowerPoint có quá nhiều thành phần.")
        if any(_unsafe_zip_name(info.filename) for info in infos):
            raise UnsupportedFile("Tệp PowerPoint chứa đường dẫn không an toàn.")
        declared = sum(max(0, info.file_size) for info in infos)
        if declared > MAX_PPTX_UNCOMPRESSED:
            raise UnsupportedFile("Tệp PowerPoint giải nén vượt quá giới hạn cho phép.")
        slides = []
        for name in archive.namelist():
            match = re.fullmatch(r"ppt/slides/slide(\d+)\.xml", name)
            if match:
                slides.append((int(match.group(1)), name))
        ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
        segs: list[Segment] = []
        for slide_no, name in sorted(slides):
            blob = archive.read(name)
            if len(blob) > MAX_PPTX_SLIDE_XML:
                raise UnsupportedFile("Trang PowerPoint quá lớn để xử lý an toàn.")
            # PPTX là tệp người dùng tải lên: chặn DTD/ENTITY trước khi parse để
            # tránh XXE/billion-laughs; nội dung slide hợp lệ không cần DTD.
            upper = blob.upper()
            if b"<!DOCTYPE" in upper or b"<!ENTITY" in upper:
                raise UnsupportedFile("Tệp PowerPoint chứa XML không an toàn.")
            try:
                root = ET.fromstring(blob)
            except ET.ParseError:
                continue
            lines = [t.text.strip() for t in root.findall(".//a:t", ns) if t.text and t.text.strip()]
            if lines:
                segs.append(Segment(text="\n".join(lines), source_ref=f"Slide {slide_no}"))
    finally:
        archive.close()
    if not segs:
        raise UnsupportedFile("Không tìm thấy nội dung chữ trong tệp PowerPoint.")
    return segs


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in {"script", "style", "noscript"}:
            self._skip += 1

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style", "noscript"} and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip and data.strip():
            self.parts.append(data.strip())


def _html(data: bytes) -> list[Segment]:
    parser = _HTMLText()
    parser.feed(decode_text(data))
    parser.close()
    text = "\n".join(parser.parts)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if not text:
        raise UnsupportedFile("Không tìm thấy nội dung chữ trong tệp HTML.")
    return [Segment(text=text, source_ref="HTML")]


def _pdf(data: bytes) -> list[Segment]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception as e:
            raise UnsupportedFile("PDF có mật khẩu, không đọc được.") from e
    segs: list[Segment] = []
    scanned_pages: list[int] = []
    for i, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception:  # noqa: BLE001
            text = ""
        if len(re.sub(r"\s", "", text)) >= 30:
            segs.append(Segment(text=text, source_ref=f"trang {i}"))
        else:
            scanned_pages.append(i)
    if scanned_pages:
        segs.extend(_render_pdf_pages(data, scanned_pages))
    return segs


def _render_pdf_pages(data: bytes, pages: list[int], max_pages: int = 30) -> list[Segment]:
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    out: list[Segment] = []
    for p in pages[:max_pages]:
        bitmap = pdf[p - 1].render(scale=2.0)
        img = bitmap.to_pil()
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        out.append(Segment(image=normalize_image(buf.getvalue()), source_ref=f"trang {p} (bản quét)"))
    pdf.close()
    return out


def ocr(image: bytes) -> str:
    """Đọc chữ trong ảnh bằng Tesseract (tiếng Việt + tiếng Anh) – dùng khi mô hình không đọc được ảnh."""
    try:
        import pytesseract
    except ImportError:
        return ""
    img = Image.open(io.BytesIO(image))
    gray = ImageOps.grayscale(img)
    if max(gray.size) < 1500:
        gray = gray.resize((gray.width * 2, gray.height * 2))
    try:
        return pytesseract.image_to_string(gray, lang="vie+eng", config="--psm 6")
    except Exception as e:  # noqa: BLE001
        log.warning("OCR lỗi: %s", e)
        try:
            return pytesseract.image_to_string(gray, config="--psm 6")
        except Exception:  # noqa: BLE001
            return ""


def chunk_text(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    parts: list[str] = []
    buf = ""
    for line in text.split("\n"):
        if len(buf) + len(line) + 1 > size and buf:
            parts.append(buf.strip())
            buf = buf[-overlap:] + "\n" + line if overlap else line
        else:
            buf = f"{buf}\n{line}" if buf else line
        while len(buf) > size * 1.5:
            parts.append(buf[:size].strip())
            buf = buf[size - overlap:]
    if buf.strip():
        parts.append(buf.strip())
    return parts
