-- Lưu secret ký webhook của Chatwoot Agent Bot (đã mã hóa ở tầng ứng dụng).
ALTER TABLE tenants ADD COLUMN IF NOT EXISTS webhook_secret_enc text;
