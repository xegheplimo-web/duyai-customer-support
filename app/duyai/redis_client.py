"""Redis: khóa theo hội thoại, giới hạn tần suất, chống gửi trùng ở mức nhanh."""
from __future__ import annotations

import uuid
from contextlib import contextmanager
from typing import Iterator

import redis

from .config import get_settings

_r: redis.Redis | None = None


def get_redis() -> redis.Redis:
    global _r
    if _r is None:
        _r = redis.Redis.from_url(get_settings().redis_url, decode_responses=True)
    return _r


def reset_redis() -> None:
    global _r
    _r = None


@contextmanager
def lock(key: str, ttl_ms: int = 120_000) -> Iterator[bool]:
    """Khóa phân tán đơn giản. Trả về True nếu lấy được khóa."""
    r = get_redis()
    token = uuid.uuid4().hex
    ok = bool(r.set(f"duyai:lock:{key}", token, nx=True, px=ttl_ms))
    try:
        yield ok
    finally:
        if ok:
            # chỉ xóa khóa nếu vẫn là của mình
            r.eval("if redis.call('get', KEYS[1]) == ARGV[1] then return redis.call('del', KEYS[1]) else return 0 end",
                   1, f"duyai:lock:{key}", token)


def seen_once(key: str, ttl_s: int = 86_400) -> bool:
    """True nếu khóa lần đầu xuất hiện (dùng chống xử lý trùng sự kiện)."""
    return bool(get_redis().set(f"duyai:seen:{key}", "1", nx=True, ex=ttl_s))


def rate_hit(key: str, window_s: int) -> int:
    """Tăng bộ đếm trong cửa sổ thời gian, trả về số lần."""
    r = get_redis()
    k = f"duyai:rate:{key}"
    n = r.incr(k)
    if n == 1:
        r.expire(k, window_s)
    return int(n)
