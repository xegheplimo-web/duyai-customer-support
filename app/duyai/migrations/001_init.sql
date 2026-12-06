-- DuyAI: lược đồ dữ liệu ban đầu. Chạy bằng tài khoản chủ sở hữu DB (không phải tài khoản ứng dụng).
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

CREATE OR REPLACE FUNCTION f_unaccent(text) RETURNS text
  LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT
  AS $$ SELECT public.unaccent('public.unaccent'::regdictionary, lower($1)) $$;

-- ===================== Bảng hệ thống (không chứa dữ liệu khách hàng) =====================
CREATE TABLE plans (
  code        text PRIMARY KEY,
  name        text NOT NULL,
  price_vnd   integer NOT NULL DEFAULT 0,
  limits      jsonb NOT NULL,
  sort_order  integer NOT NULL DEFAULT 0
);

INSERT INTO plans (code, name, price_vnd, limits, sort_order) VALUES
 ('free',  'Dùng thử',  0,      '{"ai_messages": 300,   "kb_mb": 50,   "channels": 1,  "tokens": 1500000,  "image_ops": 100,  "monthly_cost_usd": 3,   "hourly_cost_usd": 0.5}', 1),
 ('basic', 'Cơ bản',    299000, '{"ai_messages": 3000,  "kb_mb": 500,  "channels": 3,  "tokens": 15000000, "image_ops": 1000, "monthly_cost_usd": 25,  "hourly_cost_usd": 3}',   2),
 ('pro',   'Chuyên nghiệp', 799000, '{"ai_messages": 15000, "kb_mb": 3000, "channels": 10, "tokens": 80000000, "image_ops": 5000, "monthly_cost_usd": 120, "hourly_cost_usd": 12}', 3);

CREATE TABLE tenants (
  id                   serial PRIMARY KEY,
  chatwoot_account_id  integer NOT NULL UNIQUE,
  name                 text NOT NULL DEFAULT '',
  status               text NOT NULL DEFAULT 'setup' CHECK (status IN ('setup','active','suspended','deleted')),
  webhook_token        text NOT NULL UNIQUE,
  agent_bot_id         integer,
  bot_token_enc        text,
  dashboard_app_id     integer,
  inbox_ids            jsonb NOT NULL DEFAULT '[]',
  plan_code            text NOT NULL DEFAULT 'free' REFERENCES plans(code),
  provider_key_enc     text,
  auto_paused_reason   text,
  auto_paused_at       timestamptz,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE login_sessions (
  id                text PRIMARY KEY,
  chatwoot_user_id  integer NOT NULL,
  email             text NOT NULL,
  name              text NOT NULL DEFAULT '',
  accounts          jsonb NOT NULL DEFAULT '[]',
  user_token_enc    text NOT NULL,
  csrf              text NOT NULL,
  created_at        timestamptz NOT NULL DEFAULT now(),
  expires_at        timestamptz NOT NULL,
  last_verified_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX login_sessions_expires ON login_sessions(expires_at);

CREATE TABLE jobs (
  id            bigserial PRIMARY KEY,
  tenant_id     integer REFERENCES tenants(id) ON DELETE CASCADE,
  kind          text NOT NULL,
  dedupe_key    text,
  payload       jsonb NOT NULL DEFAULT '{}',
  status        text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled')),
  run_at        timestamptz NOT NULL DEFAULT now(),
  attempts      integer NOT NULL DEFAULT 0,
  max_attempts  integer NOT NULL DEFAULT 3,
  last_error    text,
  locked_by     text,
  locked_at     timestamptz,
  created_at    timestamptz NOT NULL DEFAULT now(),
  updated_at    timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX jobs_dedupe_queued ON jobs(dedupe_key) WHERE status = 'queued' AND dedupe_key IS NOT NULL;
CREATE INDEX jobs_pick ON jobs(run_at) WHERE status = 'queued';

-- ===================== Dữ liệu theo tài khoản (cách ly bằng Row-Level Security) =====================
CREATE TABLE ai_settings (
  tenant_id   integer PRIMARY KEY REFERENCES tenants(id) ON DELETE CASCADE,
  config      jsonb NOT NULL,
  version     integer NOT NULL DEFAULT 1,
  updated_by  text,
  updated_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE ai_settings_history (
  id          bigserial PRIMARY KEY,
  tenant_id   integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  version     integer NOT NULL,
  config      jsonb NOT NULL,
  updated_by  text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE documents (
  id                   bigserial PRIMARY KEY,
  tenant_id            integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  title                text NOT NULL,
  kind                 text NOT NULL CHECK (kind IN ('image','pdf','docx','xlsx','csv','txt','text')),
  mime                 text,
  file_path            text,
  file_size            bigint NOT NULL DEFAULT 0,
  sha256               text NOT NULL,
  status               text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','processing','ready','error','superseded')),
  error                text,
  enabled              boolean NOT NULL DEFAULT true,
  prefer_newer         boolean NOT NULL DEFAULT true,   -- ưu tiên thông tin mới khi trùng sản phẩm
  replaces_document_id bigint REFERENCES documents(id) ON DELETE SET NULL,
  superseded_by        bigint REFERENCES documents(id) ON DELETE SET NULL,
  summary              text,
  stats                jsonb NOT NULL DEFAULT '{}',
  created_by           text,
  created_at           timestamptz NOT NULL DEFAULT now(),
  processed_at         timestamptz
);
CREATE INDEX documents_tenant ON documents(tenant_id, created_at DESC);
CREATE INDEX documents_sha ON documents(tenant_id, sha256);

CREATE TABLE chunks (
  id           bigserial PRIMARY KEY,
  tenant_id    integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  document_id  bigint NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ord          integer NOT NULL,
  content      text NOT NULL,
  source_ref   text NOT NULL DEFAULT '',
  embedding    vector({EMBED_DIM}),
  tsv          tsvector GENERATED ALWAYS AS (to_tsvector('simple', f_unaccent(content))) STORED,
  created_at   timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chunks_doc ON chunks(tenant_id, document_id);
CREATE INDEX chunks_tsv ON chunks USING gin(tsv);
CREATE INDEX chunks_trgm ON chunks USING gin (f_unaccent(content) gin_trgm_ops);
CREATE INDEX chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);

CREATE TABLE products (
  id                  bigserial PRIMARY KEY,
  tenant_id           integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  name                text NOT NULL,
  normalized_name     text NOT NULL,
  brand               text,
  category            text,
  variant             text,               -- kích thước / phiên bản
  price               numeric(14,2),
  price_text          text,
  currency            text NOT NULL DEFAULT 'VND',
  unit                text,
  material            text,
  attributes          jsonb NOT NULL DEFAULT '{}',
  description         text,
  source_document_id  bigint REFERENCES documents(id) ON DELETE CASCADE,
  source_ref          text NOT NULL DEFAULT '',
  confidence          real NOT NULL DEFAULT 0.5,
  status              text NOT NULL DEFAULT 'active' CHECK (status IN ('active','needs_review','conflict','superseded','disabled')),
  issues              jsonb NOT NULL DEFAULT '[]',
  confirmed           boolean NOT NULL DEFAULT false,
  confirmed_by        text,
  embedding           vector({EMBED_DIM}),
  search_text         text GENERATED ALWAYS AS (
                         f_unaccent(coalesce(name,'') || ' ' || coalesce(brand,'') || ' ' || coalesce(category,'') || ' ' ||
                                    coalesce(variant,'') || ' ' || coalesce(material,'') || ' ' || coalesce(description,''))) STORED,
  created_at          timestamptz NOT NULL DEFAULT now(),
  updated_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX products_tenant ON products(tenant_id, status);
CREATE INDEX products_trgm ON products USING gin (search_text gin_trgm_ops);
CREATE INDEX products_name_trgm ON products USING gin (normalized_name gin_trgm_ops);

CREATE TABLE contact_settings (
  tenant_id        integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  contact_id       integer NOT NULL,
  contact_name     text NOT NULL DEFAULT '',
  relationship     text NOT NULL DEFAULT 'default',
  display_name     text,
  address_as       text,
  style            text,
  instructions     text,
  notes            text,
  knowledge_scope  jsonb NOT NULL DEFAULT '{"mode": "all", "document_ids": []}',
  confidential     text,
  hours            jsonb,
  ai_enabled       boolean,
  mode             text CHECK (mode IS NULL OR mode IN ('off','suggest','approve','auto')),
  memory_mode      text CHECK (memory_mode IS NULL OR memory_mode IN ('off','short','long')),
  updated_by       text,
  updated_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, contact_id)
);

CREATE TABLE conversation_states (
  tenant_id          integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  conversation_id    integer NOT NULL,
  contact_id         integer,
  inbox_id           integer,
  cw_status          text,
  mode_override      text CHECK (mode_override IS NULL OR mode_override IN ('off','suggest','approve','auto')),
  takeover           boolean NOT NULL DEFAULT false,
  takeover_at        timestamptz,
  takeover_by        text,
  takeover_reason    text,
  last_human_at      timestamptz,
  last_bot_reply_at  timestamptz,
  updated_at         timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (tenant_id, conversation_id)
);

CREATE TABLE messages (
  id                   bigserial PRIMARY KEY,
  tenant_id            integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  chatwoot_message_id  bigint NOT NULL,
  conversation_id      integer NOT NULL,
  contact_id           integer,
  inbox_id             integer,
  direction            text NOT NULL CHECK (direction IN ('in','out')),
  sender_type          text NOT NULL,
  sender_id            integer,
  private              boolean NOT NULL DEFAULT false,
  content              text NOT NULL DEFAULT '',
  attachments          jsonb NOT NULL DEFAULT '[]',
  created_at_cw        timestamptz NOT NULL,
  received_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, chatwoot_message_id)
);
CREATE INDEX messages_conv ON messages(tenant_id, conversation_id, created_at_cw, chatwoot_message_id);

CREATE TABLE ai_replies (
  id                  bigserial PRIMARY KEY,
  tenant_id           integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  conversation_id     integer NOT NULL,
  contact_id          integer,
  trigger_message_id  bigint NOT NULL,
  mode                text NOT NULL,
  outcome             text NOT NULL CHECK (outcome IN ('sent','draft','suggested','handoff','skipped','blocked','error','pending')),
  content             text,
  sources             jsonb NOT NULL DEFAULT '[]',
  guard               jsonb NOT NULL DEFAULT '{}',
  steps               jsonb NOT NULL DEFAULT '[]',
  tokens_in           integer NOT NULL DEFAULT 0,
  tokens_out          integer NOT NULL DEFAULT 0,
  cost_usd            numeric(12,6) NOT NULL DEFAULT 0,
  latency_ms          integer NOT NULL DEFAULT 0,
  cw_message_id       bigint,
  rating              smallint CHECK (rating IS NULL OR rating IN (-1, 1)),
  rating_note         text,
  corrected_content   text,
  rated_by            text,
  created_at          timestamptz NOT NULL DEFAULT now(),
  UNIQUE (tenant_id, conversation_id, trigger_message_id)
);
CREATE INDEX ai_replies_recent ON ai_replies(tenant_id, created_at DESC);

CREATE TABLE drafts (
  id                  bigserial PRIMARY KEY,
  tenant_id           integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  reply_id            bigint REFERENCES ai_replies(id) ON DELETE CASCADE,
  conversation_id     integer NOT NULL,
  contact_id          integer,
  content             text NOT NULL,
  status              text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','sent','discarded','superseded')),
  final_content       text,
  decided_by          text,
  decided_at          timestamptz,
  created_at          timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX drafts_conv ON drafts(tenant_id, conversation_id, status);

CREATE TABLE memories (
  id               bigserial PRIMARY KEY,
  tenant_id        integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  contact_id       integer NOT NULL,
  kind             text NOT NULL CHECK (kind IN ('need','product_interest','preference','address_as','history','open_request','note')),
  content          text NOT NULL,
  source           text NOT NULL DEFAULT 'ai' CHECK (source IN ('ai','user_confirmed')),
  term             text NOT NULL DEFAULT 'long' CHECK (term IN ('short','long')),
  conversation_id  integer,
  expires_at       timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  updated_at       timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX memories_contact ON memories(tenant_id, contact_id);

CREATE TABLE knowledge_suggestions (
  id          bigserial PRIMARY KEY,
  tenant_id   integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  reply_id    bigint REFERENCES ai_replies(id) ON DELETE SET NULL,
  content     text NOT NULL,
  status      text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','accepted','rejected')),
  created_by  text,
  created_at  timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE usage_counters (
  tenant_id     integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  period        text NOT NULL,            -- YYYY-MM
  ai_messages   integer NOT NULL DEFAULT 0,
  tokens_in     bigint NOT NULL DEFAULT 0,
  tokens_out    bigint NOT NULL DEFAULT 0,
  embed_tokens  bigint NOT NULL DEFAULT 0,
  image_ops     integer NOT NULL DEFAULT 0,
  cost_usd      numeric(12,6) NOT NULL DEFAULT 0,
  PRIMARY KEY (tenant_id, period)
);

CREATE TABLE usage_hourly (
  tenant_id  integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  hour       timestamptz NOT NULL,
  calls      integer NOT NULL DEFAULT 0,
  cost_usd   numeric(12,6) NOT NULL DEFAULT 0,
  PRIMARY KEY (tenant_id, hour)
);

CREATE TABLE audit_logs (
  id          bigserial PRIMARY KEY,
  tenant_id   integer NOT NULL REFERENCES tenants(id) ON DELETE CASCADE,
  actor       text NOT NULL,
  action      text NOT NULL,
  detail      jsonb NOT NULL DEFAULT '{}',
  created_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX audit_logs_tenant ON audit_logs(tenant_id, created_at DESC);
