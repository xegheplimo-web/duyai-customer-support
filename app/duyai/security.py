"""Mã hóa thông tin nhạy cảm, sinh token ngẫu nhiên, so sánh an toàn."""
from __future__ import annotations

import hashlib
import hmac
import secrets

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


def verify_hmac_signature(secret: str, raw_body: bytes, signature: str | None, timestamp: str | None) -> bool:
    """Kiểm tra chữ ký kiểu `sha256=<hex>` (Chatwoot mới có thể gửi kèm webhook). Chấp nhận 2 biến thể phổ biến."""
    if not signature:
        return False
    sig = signature.split("=", 1)[1] if "=" in signature else signature
    candidates = [hmac.new(secret.encode(), raw_body, hashlib.sha256).hexdigest()]
    if timestamp:
        candidates.append(hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256).hexdigest())
    return any(hmac.compare_digest(sig, c) for c in candidates)


def generate_master_key() -> str:
    return Fernet.generate_key().decode()
