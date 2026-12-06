-- Cách ly dữ liệu giữa các tài khoản ở tầng cơ sở dữ liệu (Row-Level Security).
-- Mỗi giao dịch của ứng dụng phải đặt app.tenant_id; không đặt => không thấy dòng nào.
DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['ai_settings','ai_settings_history','documents','chunks','products','contact_settings',
                           'conversation_states','messages','ai_replies','drafts','memories','knowledge_suggestions',
                           'usage_counters','usage_hourly','audit_logs']
  LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('ALTER TABLE %I FORCE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format($p$CREATE POLICY tenant_isolation ON %I
                      USING (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::integer)
                      WITH CHECK (tenant_id = NULLIF(current_setting('app.tenant_id', true), '')::integer)$p$, t);
  END LOOP;
END $$;
