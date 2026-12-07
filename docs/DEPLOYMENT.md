# Deployment

## Hiện tại — môi trường nội bộ

- Windows 11, Docker Desktop.
- DuyAI API: `http://127.0.0.1:3100`; worker cùng compose.
- Chatwoot CE: `http://127.0.0.1:3000`; dữ liệu tại `E:\chatwoot`.
- Image: `duyai/customer-support:1.0.0`.
- Compose: `deploy/docker-compose.duyai.yml`; env thật `deploy/.env` (không commit).

### Lệnh kiểm tra

```bash
cd F:/duyai-ai
docker compose -p duyai -f deploy/docker-compose.duyai.yml --env-file deploy/.env ps
curl -fsS http://127.0.0.1:3100/healthz
```

### Backup

```powershell
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts/windows/01-sao-luu.ps1 `
  -ChatwootDir 'E:\chatwoot' -BackupRoot 'E:\duyai-backups'
```

Task Scheduler `DuyAI-Daily-Backup` chạy 02:00; kiểm tra `LastTaskResult=0` và manifest có `chatwoot-redis.rdb`.

## Production — đã mở một phần (2026-12-07)

Đã tạo Cloudflare Tunnel `duyai-customer-support`
(`b9018178-f6ce-475e-a7e8-059e17d6dd4f`) và cấu hình ingress:

| Hostname | Origin | Trạng thái |
|---|---|---|
| `chat.duyai.app` | `http://127.0.0.1:3000` (Chatwoot) | HTTPS 200, trang `/app/login` |
| `ai.duyai.app` | `http://127.0.0.1:3100` (DuyAI API) | HTTPS 200, `/healthz` `{ok:true,db:true,redis:true}` |

- DNS: CNAME proxied cho `chat` và `ai` trỏ tunnel; **không thay đổi apex
  `duyai.app`**, site shopping hiện có vẫn nguyên.
- Chatwoot `FRONTEND_URL=https://chat.duyai.app`; DuyAI
  `DUYAI_PUBLIC_URL`/`DUYAI_WEBHOOK_BASE_URL=https://ai.duyai.app`,
  `CHATWOOT_PUBLIC_URL=https://chat.duyai.app`, cookie `Secure`.
- Agent bot webhook của cả 2 account đã trỏ về
  `https://ai.duyai.app/webhooks/chatwoot/...`.
- Tunnel chạy qua startup script người dùng
  `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\DuyAI-Cloudflare-Tunnel.vbs`;
  token lưu ngoài repo tại `%LOCALAPPDATA%\hermes\secrets\duyai-tunnel.token`.
- `worker.duyai.app` **không mở** vì worker không có HTTP endpoint; worker vẫn
  chạy nội bộ trong compose.

### Còn chặn production

- **SMTP production** cho email mời/khôi phục mật khẩu: chưa có. Không bật
  `ENABLE_ACCOUNT_SIGNUP`.
- Chưa cấu hình Cloudflare Access cho dashboard quản trị; hiện chỉ dựa vào
  đăng nhập ứng dụng.
- Healthcheck/backup offsite/rollback production vẫn cần nghiệm thu vận hành.


## Rollback

1. Dừng compose DuyAI, giữ Chatwoot.
2. Khôi phục backup gần nhất theo `docs/10-van-hanh-sao-luu-khoi-phuc.md`.
3. Chạy lại image/commit trước đó; kiểm tra `/healthz` và một hội thoại thật.
4. Ghi Incident/Issue và bằng chứng.
