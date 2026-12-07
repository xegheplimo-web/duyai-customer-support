"""Lệnh quản trị: python -m duyai.cli <lệnh>

  migrate            Tạo/cập nhật bảng dữ liệu
  serve              Chạy giao diện + API (cổng 8000)
  worker             Chạy bộ xử lý nền (trả lời tin nhắn, đọc tài liệu)
  check              Kiểm tra kết nối DB, Redis, Chatwoot, mô hình AI
  gen-keys           Sinh DUYAI_SECRET_KEY và DUYAI_MASTER_KEY
  set-plan <account_id> <free|basic|pro>
  reembed            Tạo lại embedding (sau khi đổi mô hình embedding)
  reconcile          Tính lại trùng lặp/mâu thuẫn cho mọi tài khoản
"""
from __future__ import annotations

import logging
import os
import signal
import sys
import threading

logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "gen-keys":
        import secrets

        from cryptography.fernet import Fernet
        print(f"DUYAI_SECRET_KEY={secrets.token_urlsafe(48)}")
        print(f"DUYAI_MASTER_KEY={Fernet.generate_key().decode()}")
        return 0
    from . import db
    if cmd == "migrate":
        applied = db.run_migrations()
        print("Đã áp dụng:", ", ".join(applied) if applied else "không có thay đổi")
        return 0
    if cmd == "serve":
        import uvicorn
        db.assert_not_superuser()
        uvicorn.run("duyai.main:app", host="0.0.0.0", port=int(os.environ.get("PORT", "8000")), proxy_headers=True,
                    forwarded_allow_ips=os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1"),
                    workers=int(os.environ.get("WEB_WORKERS", "2")), access_log=False)
        return 0
    if cmd == "worker":
        from .jobs.queue import worker_loop
        db.assert_not_superuser()
        stop = threading.Event()
        signal.signal(signal.SIGTERM, lambda *_: stop.set())
        signal.signal(signal.SIGINT, lambda *_: stop.set())
        n = int(os.environ.get("WORKER_THREADS", "4"))
        threads = [threading.Thread(target=worker_loop, args=(stop,), daemon=True) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return 0
    if cmd == "check":
        return _check()
    if cmd == "set-plan":
        from . import tenants
        t = tenants.get_by_account(int(argv[1]))
        if not t:
            print("Không tìm thấy tài khoản")
            return 1
        tenants.update(t["id"], plan_code=argv[2])
        tenants.audit(t["id"], "cli", "admin.plan", {"plan": argv[2]})
        print("OK")
        return 0
    if cmd == "reembed":
        return _reembed()
    if cmd == "reconcile":
        from .db import rows, system_conn
        from .knowledge.ingest import reconcile
        with system_conn() as c:
            for t in rows(c, "SELECT id FROM tenants"):
                print(t["id"], reconcile(t["id"]))
        return 0
    print(f"Lệnh không hợp lệ: {cmd}\n{__doc__}")
    return 2


def _check() -> int:
    from . import redis_client
    from .chatwoot.client import ChatwootClient
    from .config import get_settings
    from .db import scalar, system_conn
    from .providers import registry
    ok = True
    s = get_settings()
    try:
        with system_conn() as c:
            print("✓ PostgreSQL:", scalar(c, "SELECT version()").split(",")[0])
            print("  pgvector:", scalar(c, "SELECT extversion FROM pg_extension WHERE extname = 'vector'"))
    except Exception as e:  # noqa: BLE001
        ok = False
        print("✗ PostgreSQL:", e)
    try:
        redis_client.get_redis().ping()
        print("✓ Redis")
    except Exception as e:  # noqa: BLE001
        ok = False
        print("✗ Redis:", e)
    try:
        with ChatwootClient() as c:
            r = c._client.get("/api")
            print(f"✓ Chatwoot ({s.chatwoot_internal_url}): HTTP {r.status_code}", r.text[:120])
    except Exception as e:  # noqa: BLE001
        ok = False
        print("✗ Chatwoot:", e)
    try:
        res = registry.get_chat().chat([{"role": "user", "content": "Trả lời đúng một từ: OK"}], max_tokens=5)
        print(f"✓ Mô hình AI ({s.llm_provider}/{s.llm_model}):", res.text.strip()[:40])
    except Exception as e:  # noqa: BLE001
        ok = False
        print("✗ Mô hình AI:", e)
    try:
        emb = registry.get_embed()
        if emb:
            v, _ = emb.embed(["xin chào"])
            print(f"✓ Embedding ({s.embed_model}): {len(v[0])} chiều")
        else:
            print("– Embedding: tắt (chỉ tìm kiếm theo từ khóa)")
    except Exception as e:  # noqa: BLE001
        ok = False
        print("✗ Embedding:", e)
    return 0 if ok else 1


def _reembed() -> int:
    from sqlalchemy import text

    from . import tenants
    from .ai import llm
    from .db import rows, system_conn, tenant_conn, vec_literal
    from .knowledge.ingest import product_text
    with system_conn() as c:
        ts = rows(c, "SELECT id FROM tenants WHERE status <> 'deleted'")
    for t in ts:
        tenant = tenants.get(t["id"])
        with tenant_conn(t["id"]) as c:
            chunks = rows(c, "SELECT id, content FROM chunks WHERE tenant_id = :t", t=t["id"])
            prods = rows(c, "SELECT * FROM products WHERE tenant_id = :t", t=t["id"])
        cv = llm.embed(tenant, [x["content"] for x in chunks]) or []
        pv = llm.embed(tenant, [product_text(p) for p in prods]) or []
        with tenant_conn(t["id"]) as c:
            for x, v in zip(chunks, cv):
                c.execute(text("UPDATE chunks SET embedding = CAST(:v AS vector) WHERE id = :i"), {"v": vec_literal(v), "i": x["id"]})
            for x, v in zip(prods, pv):
                c.execute(text("UPDATE products SET embedding = CAST(:v AS vector) WHERE id = :i"), {"v": vec_literal(v), "i": x["id"]})
        print(f"Tài khoản {t['id']}: {len(cv)} đoạn, {len(pv)} sản phẩm")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
