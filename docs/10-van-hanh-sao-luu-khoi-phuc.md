# Vận hành: sao lưu và diễn tập khôi phục DuyAI + Chatwoot

Tài liệu này là quy trình thực hành tối thiểu. Không thay thế hợp đồng SLA hay quy trình ứng cứu sự cố chính thức.

## 1. Phạm vi

- Chatwoot PostgreSQL (`chatwoot_production`)
- DuyAI PostgreSQL (`duyai`)
- Tệp đính kèm Chatwoot (`/app/storage`)
- Tài liệu kho kiến thức DuyAI (`/data/uploads`)
- Cấu hình: `.env`, `docker-compose` của Chatwoot; `deploy/.env` của DuyAI
- Redis: **chưa nằm trong bản backup tự động**; xem mục 5.

## 2. Tạo bản sao lưu

```powershell
cd F:\duyai-ai
powershell -NoProfile -ExecutionPolicy Bypass `
  -File scripts\windows\01-sao-luu.ps1 `
  -ChatwootDir 'E:\chatwoot' -BackupRoot 'E:\duyai-backups'
```

Kết quả phải có:
- `chatwoot.dump`, `duyai.dump`;
- `chatwoot-env`, `chatwoot-docker-compose.yml`, `duyai.env`;
- `chatwoot-storage`, `duyai-uploads`;
- `manifest.json`.

Kiểm tra nhanh:

```powershell
$bk = Get-ChildItem 'E:\duyai-backups' -Directory | Sort-Object Name -Descending | Select-Object -First 1
Get-Content (Join-Path $bk.FullName 'manifest.json')
```

## 3. Diễn tập khôi phục vào môi trường cô lập

> Không restore đè lên DB đang chạy. Luôn dùng container/DB tạm và cổng khác.

### 3.1. PostgreSQL tạm

```bash
docker run -d --name duyai-restore-pg -p 5434:5432 \
  -e POSTGRES_USER=chatwoot \
  -e POSTGRES_PASSWORD='<mật-khẩu-tạm>' \
  -e POSTGRES_DB=postgres \
  -v 'E:/duyai-backups/<stamp>:/backup:ro' \
  pgvector/pgvector:pg16
```

Tạo DB và restore:

```bash
docker exec -e PGPASSWORD='<mật-khẩu-tạm>' duyai-restore-pg \
  psql -U chatwoot -d postgres -c 'CREATE DATABASE chatwoot_production;' \
  -c 'CREATE DATABASE duyai;'

docker exec -e PGPASSWORD='<mật-khẩu-tạm>' duyai-restore-pg \
  pg_restore -U chatwoot -d chatwoot_production --no-owner --no-privileges --exit-on-error /backup/chatwoot.dump

docker exec -e PGPASSWORD='<mật-khẩu-tạm>' duyai-restore-pg \
  pg_restore -U chatwoot -d duyai --no-owner --no-privileges --exit-on-error /backup/duyai.dump
```

Đếm dữ liệu:

```bash
docker exec -e PGPASSWORD='<mật-khẩu-tạm>' duyai-restore-pg \
  psql -U chatwoot -d chatwoot_production -At -c \
  "select 'accounts='||count(*) from accounts union all select 'conversations='||count(*) from conversations union all select 'messages='||count(*) from messages;"

docker exec -e PGPASSWORD='<mật-khẩu-tạm>' duyai-restore-pg \
  psql -U chatwoot -d duyai -At -c \
  "select 'tenants='||count(*) from tenants union all select 'products='||count(*) from products union all select 'ai_replies='||count(*) from ai_replies;"
```

### 3.2. Chatwoot Rails trên DB tạm

```bash
docker run --rm --network chatwoot_default \
  --env-file 'E:/chatwoot/.env' \
  -e POSTGRES_HOST=host.docker.internal -e POSTGRES_PORT=5434 \
  -e RAILS_ENV=production -e NODE_ENV=production \
  chatwoot/chatwoot:v4.20.3-ce \
  bundle exec rails runner 'puts "ACCOUNTS=#{Account.count}"; puts "CONVERSATIONS=#{Conversation.count}"; puts "MESSAGES=#{Message.count}"'
```

Nếu cần kiểm tra đăng nhập, chạy thêm một container Rails ở cổng 3001 và gọi `POST /auth/sign_in`, sau đó `GET /api/v1/accounts/1/conversations` bằng token trả về.

### 3.3. DuyAI API trên DB tạm

Tạo role `duyai_app` trong DB tạm và cấp quyền, rồi chạy image DuyAI với `DUYAI_DATABASE_URL` trỏ vào DB tạm. Kiểm tra:

```bash
curl -fsS http://127.0.0.1:3101/healthz
# kỳ vọng: {"ok":true,"db":true,"redis":true}
```

### 3.4. Tệp đính kèm

So sánh SHA-256 của file trong `duyai-uploads` với file đang chạy:

```bash
sha256sum 'E:/duyai-backups/<stamp>/duyai-uploads/<path>'
docker exec duyai-duyai-api-1 sha256sum '/data/uploads/<path>'
```

### 3.5. Dọn dẹp

```bash
docker rm -f duyai-restore-api duyai-restore-chatwoot duyai-restore-pg
```

## 4. Tiêu chí diễn tập đạt

- Cả hai dump restore không lỗi.
- Số bản ghi chính khớp bản đang chạy.
- Chatwoot Rails đọc được DB; đăng nhập được; danh sách hội thoại trả về.
- DuyAI `/healthz` trả `db: true`.
- File upload khớp SHA-256.
- Không có thay đổi nào trên DB production.

## 5. Redis

Redis của Chatwoot chứa cache và Sidekiq queue, không phải nguồn dữ liệu nghiệp vụ chính. Khi thay thế máy:
- chấp nhận mất job đang chờ;
- hoặc backup thêm `dump.rdb`/`appendonly.aof` từ container Redis và khôi phục vào Redis mới;
- không restore Redis cũ đè lên Redis đang chạy khi chưa dừng worker.

Nếu cần RPO = 0 cho job đang chờ, phải bổ sung backup Redis + quy trình dừng worker trước khi restore.

## 6. Lịch và lưu trữ

Tối thiểu:
- backup hằng ngày;
- giữ 7 bản ngày + 4 bản tuần;
- kiểm tra restore mỗi tháng;
- backup ra ngoài máy phải mã hóa và không chứa mật khẩu dạng plaintext.

Hiện tại đã tạo Task Scheduler `DuyAI-Daily-Backup` chạy hằng ngày lúc 02:00 dưới phiên đăng nhập của `atton`; lần chạy thử tạo bản backup thành công (`LastTaskResult=0`). Task chưa có retention tự động; cần bổ sung chính sách xóa bản cũ và mã hóa nếu đưa backup ra ngoài máy.
