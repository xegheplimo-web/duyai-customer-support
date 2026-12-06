# Bằng chứng kiểm thử

| Tệp | Nội dung |
|---|---|
| `ket-qua-kiem-thu.txt` | Kết quả `pytest -v`: 40/40 đạt (nghiệm thu mục 18, API/bảo mật, đơn vị) trên PostgreSQL 16 + pgvector và Redis thật |
| `kiem-thu-trinh-duyet.txt` | Nhật ký đi hết quy trình bằng Chromium (`tests/e2e/ui_walkthrough.py`) – không có lỗi JavaScript |
| `screenshots/` | 17 ảnh chụp giao diện (máy tính + điện thoại), chụp tự động trong lúc kiểm thử |

Chạy lại: xem `docs/05-cai-dat-van-hanh.md` → "Chạy kiểm thử". Kiểm thử trình duyệt cần chạy `tests.e2e.mock_chatwoot_server`, `duyai.cli serve`, `duyai.cli worker` rồi `python -m tests.e2e.ui_walkthrough`.
