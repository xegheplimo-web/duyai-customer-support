-- CI-only PostgreSQL bootstrap. The app connects as a non-superuser role
-- so Row-Level Security is active; migrations use the postgres admin role.
CREATE ROLE duyai_app LOGIN PASSWORD 'apppass' NOSUPERUSER NOCREATEDB NOCREATEROLE;
CREATE DATABASE duyai OWNER duyai_app;

\connect duyai
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
GRANT ALL ON SCHEMA public TO duyai_app;
