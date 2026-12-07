-- Cho phép tài liệu PowerPoint/HTML đã được parser runtime hỗ trợ.
-- Giữ nguyên các loại cũ; migration idempotent để chạy lại an toàn.
ALTER TABLE documents DROP CONSTRAINT IF EXISTS documents_kind_check;
ALTER TABLE documents ADD CONSTRAINT documents_kind_check
  CHECK (kind IN ('image','pdf','docx','xlsx','pptx','html','csv','txt','text'));
