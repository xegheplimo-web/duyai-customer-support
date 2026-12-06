"""Kết nối PostgreSQL, chạy migration và mở phiên làm việc đã gắn tài khoản (tenant).

Nguyên tắc cách ly:
- Mọi bảng chứa dữ liệu khách hàng bật Row-Level Security (RLS) với chính sách theo `app.tenant_id`.
- Ứng dụng chỉ đọc/ghi dữ liệu đó qua `tenant_conn(tenant_id)`, hàm này đặt `app.tenant_id` trong giao dịch.
- Ứng dụng KHÔNG được kết nối bằng superuser (superuser bỏ qua RLS) – kiểm tra khi khởi động.
"""
from __future__ import annotations

import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url

from .config import get_settings

log = logging.getLogger("duyai.db")

_engine: Engine | None = None
MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def _normalize(url: str) -> str:
    # Chấp nhận postgres:// hoặc postgresql:// và dùng driver psycopg (v3)
    url = re.sub(r"^postgres(ql)?://", "postgresql+psycopg://", url)
    return url


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = create_engine(
            _normalize(get_settings().database_url), pool_pre_ping=True, pool_size=10, max_overflow=10, future=True
        )
    return _engine


def dispose_engine() -> None:
    global _engine
    if _engine is not None:
        _engine.dispose()
        _engine = None


@contextmanager
def system_conn() -> Iterator[Connection]:
    """Giao dịch cho bảng hệ thống (tenants, jobs, plans, login_sessions). Không thấy dữ liệu khách hàng."""
    with get_engine().begin() as conn:
        yield conn


@contextmanager
def tenant_conn(tenant_id: int) -> Iterator[Connection]:
    """Giao dịch bị giới hạn trong dữ liệu của đúng một tài khoản (RLS)."""
    if not isinstance(tenant_id, int) or tenant_id <= 0:
        raise ValueError("tenant_id không hợp lệ")
    with get_engine().begin() as conn:
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": str(tenant_id)})
        yield conn


def rows(conn: Connection, sql: str, **params: Any) -> list[dict[str, Any]]:
    return [dict(r._mapping) for r in conn.execute(text(sql), params)]


def row(conn: Connection, sql: str, **params: Any) -> dict[str, Any] | None:
    r = conn.execute(text(sql), params).first()
    return dict(r._mapping) if r else None


def scalar(conn: Connection, sql: str, **params: Any) -> Any:
    return conn.execute(text(sql), params).scalar()


def vec_literal(v: list[float] | None) -> str | None:
    if v is None:
        return None
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


# ----------------------------------------------------------------------------- migrations
def run_migrations() -> list[str]:
    """Áp dụng các file migrations/*.sql chưa chạy. Dùng tài khoản chủ sở hữu (DUYAI_DATABASE_ADMIN_URL)."""
    s = get_settings()
    admin_url = _normalize(s.database_admin_url or s.database_url)
    app_user = make_url(_normalize(s.database_url)).username
    admin_user = make_url(admin_url).username
    eng = create_engine(admin_url, future=True)
    applied: list[str] = []
    try:
        with eng.begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS schema_migrations (version text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"))
            done = {r[0] for r in conn.execute(text("SELECT version FROM schema_migrations"))}
        for f in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if f.stem in done:
                continue
            sql = f.read_text(encoding="utf-8").replace("{EMBED_DIM}", str(int(s.embed_dim)))
            with eng.begin() as conn:
                # Dùng cursor gốc, không truyền tham số => psycopg không diễn giải ký tự % trong SQL
                conn.connection.dbapi_connection.cursor().execute(sql)  # type: ignore[union-attr]
                conn.execute(text("INSERT INTO schema_migrations(version) VALUES (:v)"), {"v": f.stem})
            applied.append(f.stem)
            log.info("Đã áp dụng migration %s", f.stem)
        if app_user and app_user != admin_user:
            with eng.begin() as conn:
                conn.exec_driver_sql(
                    f'GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO "{app_user}";'
                    f'GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO "{app_user}";'
                    f'GRANT EXECUTE ON ALL FUNCTIONS IN SCHEMA public TO "{app_user}";'
                    f'REVOKE INSERT, UPDATE, DELETE ON schema_migrations FROM "{app_user}";'
                )
    finally:
        eng.dispose()
    return applied


def assert_not_superuser() -> None:
    """Superuser bỏ qua RLS → từ chối chạy, trừ khi cho phép rõ ràng (chỉ dùng khi phát triển)."""
    with system_conn() as conn:
        is_super = scalar(conn, "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")
    if is_super:
        msg = ("Tài khoản DB của ứng dụng là superuser nên Row-Level Security không có hiệu lực. "
               "Hãy dùng tài khoản riêng (xem scripts cài đặt).")
        if os.environ.get("DUYAI_ALLOW_SUPERUSER") == "1":
            log.warning(msg)
        else:
            raise RuntimeError(msg)
