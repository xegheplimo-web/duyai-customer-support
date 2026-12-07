"""Đi hết quy trình bằng trình duyệt thật (Chromium/Playwright) và chụp màn hình làm bằng chứng nghiệm thu.

Cần: mock_chatwoot_server (cổng 3000), DuyAI serve (3100) và worker đang chạy.
  python -m tests.e2e.ui_walkthrough <thư-mục-ảnh>
"""
from __future__ import annotations

import os
import hashlib
import hmac
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
import psycopg
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

from duyai.security import decrypt

BASE = os.environ.get("E2E_BASE", "http://localhost:3100")
MOCK = os.environ.get("E2E_MOCK", "http://localhost:3000")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "evidence/screenshots")
OUT.mkdir(parents=True, exist_ok=True)
errors: list[str] = []


def _font(candidates: list[str], size: int):
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return ImageFont.truetype(candidate, size)
    return ImageFont.load_default(size=size)


def price_image(path: Path) -> None:
    img = Image.new("RGB", (1100, 520), "white")
    d = ImageDraw.Draw(img)
    f_b = _font([os.environ.get("E2E_FONT_BOLD", ""), "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                 "C:/Windows/Fonts/arialbd.ttf"], 40)
    f = _font([os.environ.get("E2E_FONT", ""), "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
               "C:/Windows/Fonts/arial.ttf"], 34)
    d.text((40, 30), "BẢNG GIÁ ĐỆM HƠI INTEX", fill="black", font=f_b)
    for i, line in enumerate(["Đệm hơi Intex 1m5 x 2m - 450.000đ", "Đệm hơi Intex 1m8 x 2m - 520.000đ",
                              "Đệm hơi Intex 99cm x 1m9 - 320.000đ", "Bơm điện Bestway - 150.000đ"]):
        d.text((40, 120 + i * 90), line, fill="black", font=f)
    img.save(path)


def excel(path: Path) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "Phụ kiện"
    ws.append(["STT", "Tên sản phẩm", "Kích thước", "Giá bán", "Chất liệu", "Bảo hành"])
    ws.append([1, "Gối hơi du lịch Intex", "43x28cm", 85000, "PVC nhung", "3 tháng"])
    ws.append([2, "Ghế hơi lười Bestway", "112x112x66cm", 690000, "PVC", "6 tháng"])
    ws.append([3, "Miếng vá đệm hơi", "", None, "PVC", ""])
    wb.save(path)


def shot(page, name: str, full: bool = True) -> None:
    page.wait_for_timeout(600)
    page.screenshot(path=str(OUT / f"{name}.png"), full_page=full)
    print("📸", name)


def wait_docs_ready(page, timeout: float = 60) -> None:
    t0 = time.time()
    while time.time() - t0 < timeout:
        page.wait_for_timeout(1500)
        busy = page.locator("#docBody .badge", has_text="Đang xử lý").count() + page.locator("#docBody .badge", has_text="Chờ xử lý").count()
        if page.locator("#docBody tr").count() and not busy:
            return
    raise RuntimeError("Tài liệu xử lý quá lâu")


def main() -> int:
    tmp = Path(os.environ.get("E2E_TMP") or tempfile.mkdtemp(prefix="duyai-e2e-files-"))
    tmp.mkdir(parents=True, exist_ok=True)
    price_image(tmp / "bang-gia-dem-hoi.png")
    excel(tmp / "phu-kien.xlsx")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1366, "height": 900}, locale="vi-VN")
        page = ctx.new_page()
        page.on("console", lambda m: errors.append(f"{page.url}: {m.text}") if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"{page.url}: {e}"))

        page.goto(BASE + "/")
        shot(page, "01-dang-nhap")
        page.fill("#email", "chu@demhoi.vn")
        page.fill("#password", "matkhau123")
        page.click("#pwForm button")
        page.wait_for_url("**/a/1/setup")
        page.wait_for_selector("#connectState:has-text('Chưa kết nối')")
        shot(page, "02-thiet-lap-ban-dau")
        page.click("#btnConnect")
        page.wait_for_selector("#connectState:has-text('Đã kết nối')")
        page.locator("#inboxList input").first.check()
        page.click("#btnInboxes")
        page.wait_for_timeout(1200)
        shot(page, "03-thiet-lap-da-ket-noi")

        page.goto(BASE + "/a/1/knowledge")
        page.set_input_files("#fileInput", [str(tmp / "bang-gia-dem-hoi.png"), str(tmp / "phu-kien.xlsx")])
        page.wait_for_selector("text=AI đang xử lý")
        page.click("#btnTextDoc")
        page.fill("#tdTitle", "Chính sách cửa hàng")
        page.fill("#tdContent", "Chính sách đổi trả: đổi mới trong 7 ngày nếu lỗi do nhà sản xuất.\nGiao hàng toàn quốc, phí giao hàng 30.000đ, miễn phí cho đơn từ 1.000.000đ.\nĐịa chỉ: 12 Lê Lợi, Quận 1, TP.HCM. Hotline 0909 000 111.")
        page.click("#btnSaveText")
        page.click("[data-tab=docs]")
        wait_docs_ready(page)
        shot(page, "04-kho-kien-thuc-tai-lieu")
        # Thêm báo giá đại lý có giá khác, không ưu tiên mới → hệ thống phát hiện mâu thuẫn
        page.uncheck("#preferNewer")
        page.click("#btnTextDoc") if page.locator("#textDocForm.hidden").count() else None
        page.fill("#tdTitle", "Báo giá đại lý gửi")
        page.fill("#tdContent", "Đệm hơi Intex 1m8 x 2m - 499.000đ")
        page.click("#btnSaveText")
        wait_docs_ready(page)
        page.click("[data-tab=products]")
        page.wait_for_timeout(800)
        shot(page, "05-kho-kien-thuc-san-pham")
        page.select_option("#prodFilter", "issues")
        page.wait_for_timeout(800)
        shot(page, "06-kho-kien-thuc-can-xem-lai")
        page.click("[data-tab=search]")
        page.fill("#testQ", "đệm 1m5 giá bao nhiêu")
        page.click("#btnTestQ")
        page.wait_for_timeout(800)
        shot(page, "07-kho-kien-thuc-tim-kiem")

        page.goto(BASE + "/a/1/settings")
        page.click("#tplRow button:has-text('Nhân viên bán hàng')")
        page.fill("#nlDesc", "Trợ lý tên là Mai, tư vấn bán hàng thân thiện, trả lời ngắn gọn")
        page.click("#btnNl")
        page.wait_for_selector("#nlResult:has-text('Đã điền')")
        page.fill("[name=business_info]", "Shop Đệm Hơi Duy – 12 Lê Lợi, Q1, TP.HCM – Hotline 0909 000 111 – mở cửa 8h-21h")
        page.click("#btnSaveCfg")
        page.wait_for_selector("text=Đã lưu cài đặt AI")
        shot(page, "08-cai-dat-ai")

        page.goto(BASE + "/a/1/contacts")
        page.fill("#cQ", "Lan")
        page.click("#btnCQ")
        page.click("#cFound a")
        page.wait_for_selector("#contactEditor form")
        page.select_option("#contactEditor [name=relationship]", "vip")
        page.fill("#contactEditor [name=address_as]", "chị Lan")
        page.fill("#contactEditor [name=instructions]", "Khách VIP lâu năm, luôn cảm ơn chị đã ủng hộ shop")
        page.fill("#contactEditor input[placeholder^='Thêm điều cần nhớ']", "Nhà có 2 bé, hay mua đệm cỡ 1m8")
        page.click("#contactEditor button:has-text('Thêm')")
        page.wait_for_timeout(700)
        page.click("#contactEditor button:has-text('Lưu cài đặt riêng')")
        page.wait_for_selector("text=Đã lưu cài đặt riêng")
        shot(page, "09-cai-dat-rieng-lien-he")

        page.goto(BASE + "/a/1/playground")
        page.fill("#pgMsg", "Đệm hơi Intex 1m5 x 2m giá bao nhiêu shop?")
        page.click("#pgSend")
        page.wait_for_selector("#pgResult .card h3")
        shot(page, "10-kiem-thu-ai")
        page.fill("#pgMsg", "Shop có lều cắm trại không, giảm giá bao nhiêu?")
        page.check("#pgCompare")
        page.fill("#pgStyle", "Rất vui vẻ, dùng emoji")
        page.click("#pgSend")
        page.wait_for_selector(".compare")
        shot(page, "11-kiem-thu-so-sanh-va-chan-bia")

        page.goto(BASE + "/a/1/setup")
        page.click("#modeSwitch button:has-text('Chờ duyệt')")
        page.click("#btnActivate")
        page.wait_for_selector("#activeState:has-text('AI đang hoạt động')")
        shot(page, "12-thiet-lap-hoan-tat")

        # Khách nhắn tin thật qua Chatwoot → webhook → AI soạn bản nháp
        state = httpx.get(MOCK + "/demo/state").json()
        conv = state["convs"][0]
        assert httpx.get(BASE + "/healthz").json()["ok"] is True
        token = _webhook_token()
        secret = _webhook_secret()
        assert token and secret, "không đọc được webhook token/secret"
        payload = httpx.get(MOCK + "/demo/payload", params={"conv": conv, "content": "Chào shop, đệm hơi Intex 1m8 x 2m giá bao nhiêu vậy?"}).json()
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        ts = str(int(time.time()))
        sig = hmac.new(secret.encode(), f"{ts}.".encode() + body, hashlib.sha256).hexdigest()
        headers = {"Content-Type": "application/json", "X-Chatwoot-Timestamp": ts,
                   "X-Chatwoot-Signature": f"sha256={sig}"}
        assert httpx.post(f"{BASE}/webhooks/chatwoot/{token}", content=body, headers=headers).status_code == 200
        page.wait_for_timeout(5000)
        page.goto(f"{MOCK}/demo/conversation/{conv}")
        page.frame_locator("#app").locator("h3:has-text('Bản nháp chờ duyệt')").wait_for(timeout=15000)
        assert page.frame_locator("#app").locator("#contactEditor [name=relationship], [name=relationship]").first.input_value() == "vip", "Cài đặt VIP phải được giữ"
        shot(page, "13-tab-tro-ly-ai-trong-chatwoot", full=False)
        frame = page.frame_locator("#app")
        frame.locator("button:has-text('Gửi cho khách')").click()
        page.wait_for_timeout(1500)
        sent = [c for c in httpx.get(MOCK + "/demo/state").json()["sent"] if not c["body"].get("private")]
        print("Tin đã gửi cho khách:", [c["body"]["content"] for c in sent])
        assert sent, "Không có tin nhắn nào được gửi cho khách"
        assert "Mai" not in sent[-1]["body"]["content"], "Tin gửi còn lặp tên trợ lý"

        page.goto(BASE + "/a/1/logs")
        page.wait_for_selector("#lgList details")
        page.locator("#lgList details").first.click()
        shot(page, "14-nhat-ky-chat-luong")
        page.goto(BASE + "/a/1/plan")
        page.wait_for_selector("#usageCard h2")
        shot(page, "15-goi-su-dung")

        m = browser.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, locale="vi-VN")
        m.add_cookies(ctx.cookies())
        mp = m.new_page()
        mp.on("pageerror", lambda e: errors.append(f"mobile: {e}"))
        mp.goto(BASE + "/a/1/knowledge")
        mp.wait_for_selector("#prodBody tr")
        shot(mp, "16-dien-thoai-kho-kien-thuc", full=False)
        mp.goto(BASE + "/a/1/setup")
        mp.wait_for_timeout(1000)
        mp.click("#menuBtn")
        shot(mp, "17-dien-thoai-menu", full=False)
        browser.close()
    if errors:
        print("LỖI JAVASCRIPT:\n" + "\n".join(errors))
        return 1
    print("Không có lỗi JavaScript trên mọi trang.")
    return 0


def _webhook_token() -> str:
    dsn = os.environ.get("E2E_DATABASE_URL") or os.environ.get("DUYAI_DATABASE_ADMIN_URL", "")
    if dsn:
        dsn = dsn.replace("postgresql+psycopg://", "postgresql://")
        with psycopg.connect(dsn) as c:
            row = c.execute("SELECT webhook_token FROM tenants WHERE chatwoot_account_id = 1").fetchone()
        return row[0] if row else ""
    out = subprocess.run(["psql", "-h", "/tmp", "-p", "5433", "-U", "postgres", "-d", "duyai_e2e", "-Atc",
                          "SELECT webhook_token FROM tenants WHERE chatwoot_account_id = 1"], capture_output=True, text=True)
    return out.stdout.strip()


def _webhook_secret() -> str:
    dsn = os.environ.get("E2E_DATABASE_URL") or os.environ.get("DUYAI_DATABASE_ADMIN_URL", "")
    if not dsn:
        return ""
    dsn = dsn.replace("postgresql+psycopg://", "postgresql://")
    with psycopg.connect(dsn) as c:
        row = c.execute("SELECT webhook_secret_enc FROM tenants WHERE chatwoot_account_id = 1").fetchone()
    return (decrypt(row[0]) if row and row[0] else "") or ""


if __name__ == "__main__":
    sys.exit(main())
