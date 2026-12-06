"""Hàng đợi công việc lưu trong PostgreSQL (bền vững, xem được trạng thái, không mất khi khởi động lại).

- `dedupe_key`: mỗi khóa chỉ có tối đa một việc đang chờ. Dùng để gom tin nhắn liên tiếp của cùng một
  hội thoại (debounce) – tin mới đến sẽ lùi giờ chạy thay vì tạo việc mới.
- Nhiều worker chạy song song an toàn nhờ `FOR UPDATE SKIP LOCKED`.
"""
from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
import traceback
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import text

from ..config import get_settings
from ..db import row, rows, system_conn

log = logging.getLogger("duyai.jobs")

Handler = Callable[[dict[str, Any]], None]
HANDLERS: dict[str, Handler] = {}
WORKER_ID = f"{socket.gethostname()}-{os.getpid()}"


class RetryLater(Exception):
    """Ném ra khi việc cần chạy lại sau (vd. hội thoại đang bị khóa)."""

    def __init__(self, delay: float = 2.0):
        super().__init__(f"retry in {delay}s")
        self.delay = delay


def handler(kind: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn
    return deco


def enqueue(kind: str, payload: dict[str, Any], *, tenant_id: int | None = None, dedupe_key: str | None = None,
            delay: float = 0.0, max_attempts: int = 3, debounce: bool = False) -> int | None:
    run_at = datetime.now(timezone.utc) + timedelta(seconds=delay)
    params = {"t": tenant_id, "k": kind, "d": dedupe_key, "p": json.dumps(payload, ensure_ascii=False),
              "r": run_at, "m": max_attempts}
    with system_conn() as conn:
        if dedupe_key:
            on_conflict = ("DO UPDATE SET run_at = GREATEST(jobs.run_at, EXCLUDED.run_at), payload = EXCLUDED.payload, updated_at = now()"
                           if debounce else "DO NOTHING")
            r = row(conn, f"""INSERT INTO jobs(tenant_id, kind, dedupe_key, payload, run_at, max_attempts)
                              VALUES (:t, :k, :d, CAST(:p AS jsonb), :r, :m)
                              ON CONFLICT (dedupe_key) WHERE status = 'queued' AND dedupe_key IS NOT NULL
                              {on_conflict} RETURNING id""", **params)
        else:
            r = row(conn, """INSERT INTO jobs(tenant_id, kind, payload, run_at, max_attempts)
                             VALUES (:t, :k, CAST(:p AS jsonb), :r, :m) RETURNING id""", **params)
    return r["id"] if r else None


def _claim() -> dict[str, Any] | None:
    with system_conn() as conn:
        return row(conn, """
            UPDATE jobs SET status = 'running', locked_by = :w, locked_at = now(), attempts = attempts + 1, updated_at = now()
            WHERE id = (SELECT id FROM jobs WHERE status = 'queued' AND run_at <= now()
                        ORDER BY run_at, id FOR UPDATE SKIP LOCKED LIMIT 1)
            RETURNING *""", w=WORKER_ID)


def _finish(job_id: int, status: str, error: str | None = None, retry_in: float | None = None,
            keep_attempt: bool = False) -> None:
    with system_conn() as conn:
        if retry_in is not None:
            conn.execute(text("""UPDATE jobs SET status = 'queued', run_at = now() + make_interval(secs => :s),
                                 last_error = :e, locked_by = NULL, attempts = attempts - :ka, updated_at = now()
                                 WHERE id = :id"""), {"s": retry_in, "e": error, "id": job_id, "ka": 1 if keep_attempt else 0})
        else:
            conn.execute(text("UPDATE jobs SET status = :st, last_error = :e, locked_by = NULL, updated_at = now() WHERE id = :id"),
                         {"st": status, "e": error, "id": job_id})


def run_one() -> bool:
    """Lấy và chạy một việc đến hạn. Trả về False nếu không có việc."""
    job = _claim()
    if not job:
        return False
    fn = HANDLERS.get(job["kind"])
    if fn is None:
        _finish(job["id"], "failed", f"Không có xử lý cho loại việc {job['kind']}")
        return True
    try:
        fn(job)
        _finish(job["id"], "done")
    except RetryLater as e:
        _finish(job["id"], "queued", str(e), retry_in=e.delay, keep_attempt=True)
    except Exception as e:  # noqa: BLE001
        log.exception("Việc %s (%s) lỗi", job["id"], job["kind"])
        err = f"{type(e).__name__}: {e}\n{traceback.format_exc()[-1500:]}"
        if job["attempts"] < job["max_attempts"]:
            _finish(job["id"], "queued", err, retry_in=min(60, 5 * 2 ** (job["attempts"] - 1)))
        else:
            _finish(job["id"], "failed", err)
    return True


def run_due(max_jobs: int = 1000) -> int:
    """Chạy mọi việc đã đến hạn (dùng trong kiểm thử và lệnh quản trị)."""
    n = 0
    while n < max_jobs and run_one():
        n += 1
    return n


def requeue_stale(minutes: int = 10) -> int:
    with system_conn() as conn:
        r = conn.execute(text("""UPDATE jobs SET status = 'queued', locked_by = NULL, updated_at = now()
                                 WHERE status = 'running' AND locked_at < now() - make_interval(mins => :m)"""), {"m": minutes})
        return r.rowcount or 0


def cleanup(days: int = 14) -> None:
    with system_conn() as conn:
        conn.execute(text("DELETE FROM jobs WHERE status IN ('done','cancelled') AND updated_at < now() - make_interval(days => :d)"), {"d": days})


def pending_for_tenant(tenant_id: int, kinds: tuple[str, ...] = ("ingest_document",)) -> list[dict[str, Any]]:
    with system_conn() as conn:
        return rows(conn, "SELECT id, kind, status, attempts, last_error, payload FROM jobs WHERE tenant_id = :t AND kind = ANY(:k) AND status IN ('queued','running') ORDER BY id",
                    t=tenant_id, k=list(kinds))


def worker_loop(stop: threading.Event | None = None) -> None:
    from . import handlers  # noqa: F401  – đăng ký các handler

    poll = get_settings().worker_poll_seconds
    last_maint = 0.0
    log.info("Worker %s bắt đầu", WORKER_ID)
    while not (stop and stop.is_set()):
        try:
            if time.time() - last_maint > 60:
                requeue_stale()
                cleanup()
                last_maint = time.time()
            if not run_one():
                time.sleep(poll)
        except Exception:  # noqa: BLE001
            log.exception("Lỗi vòng lặp worker")
            time.sleep(2)
