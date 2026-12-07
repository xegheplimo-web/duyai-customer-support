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

## Production — chưa triển khai

Điều kiện bắt buộc:

- Cloudflare token có quyền DNS + Tunnel cho `duyai.app`, hoặc chủ sở hữu tạo DNS.
- Subdomain đã xác nhận: `chat.duyai.app`, `ai.duyai.app`, `worker.duyai.app` (hoặc tên khác).
- SMTP production cho email mời/khôi phục.
- HTTPS công khai, không dùng quick tunnel làm địa chỉ chính thức.
- Healthcheck, log, backup offsite mã hóa và quy trình rollback.

Không tự ý mở đăng ký công khai, không deploy production khi chưa có phê duyệt của chủ sở hữu.

## Rollback

1. Dừng compose DuyAI, giữ Chatwoot.
2. Khôi phục backup gần nhất theo `docs/10-van-hanh-sao-luu-khoi-phuc.md`.
3. Chạy lại image/commit trước đó; kiểm tra `/healthz` và một hội thoại thật.
4. Ghi Incident/Issue và bằng chứng.
