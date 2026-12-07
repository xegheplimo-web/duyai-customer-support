"""Mã hóa thông tin nhạy cảm, sinh token ngẫu nhiên, so sánh an toàn."""
from __future__ import annotations

import hashlib
import hmac
import secrets
import time

from cryptography.fernet import Fernet, InvalidToken

from .config import get_settings


def _fernet() -> Fernet:
    return Fernet(get_settings().master_key.encode())


def encrypt(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    return _fernet().encrypt(value.encode()).decode()


def decrypt(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return _fernet().decrypt(value.encode()).decode()
    except InvalidToken:
        return None


def random_token(nbytes: int = 24) -> str:
    return secrets.token_urlsafe(nbytes)


def safe_equals(a: str | None, b: str | None) -> bool:
    if a is None or b is None:
        return False
    return hmac.compare_digest(a.encode(), b.encode())


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def verify_hmac_signature(secret: str, raw_body: bytes, signature: str | None, timestamp: str | None,
                          *, max_age_seconds: int = 300, now: int | None = None) -> bool:
    """Kiểm tra chữ ký Chatwoot và độ tươi của timestamp.

    Chữ ký có dạng `sha256=<hex HMAC-SHA256(secret, "<timestamp>.<raw-body>")`.
    Timestamp phải là số nguyên Unix (giây) và chênh lệch tuyệt đối so với `now`
    không được lớn hơn `max_age_seconds`.
    """
    if not signature or not timestamp or not signature.startswith("sha256="):
        return False
    if not timestamp.isascii() or not timestamp.isdigit():
        return False
    current = int(time.time()) if now is None else now
    if abs(current - int(timestamp)) > max_age_seconds:
        return False
    sig = signature.split("=", 1)[1]
    expected = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected)


def generate_master_key() -> str:
    return Fernet.generate_key().decode()
