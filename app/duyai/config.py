"""Cấu hình hệ thống, đọc từ biến môi trường (file .env)."""
from __future__ import annotations

import json
from functools import lru_cache
from urllib.parse import urlparse

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_hostname(host: str | None) -> str:
    if not host:
        return ""
    h = host.strip().lower().rstrip(".")
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    try:
        return h.encode("idna").decode("ascii")
    except UnicodeError:
        return h


def hostname_from_url(url: str) -> str:
    try:
        return normalize_hostname(urlparse(url).hostname)
    except ValueError:
        return ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="", extra="ignore")

    # --- Ứng dụng ---
    app_env: str = Field("production", alias="APP_ENV")
    # URL công khai của dịch vụ AI, trình duyệt và Chatwoot dùng để gọi tới
    public_url: str = Field("http://localhost:3100", alias="DUYAI_PUBLIC_URL")
    # URL mà Chatwoot (trong Docker) dùng để gửi webhook tới dịch vụ AI
    webhook_base_url: str = Field("http://duyai-api:8000", alias="DUYAI_WEBHOOK_BASE_URL")
    webhook_max_age_seconds: int = Field(300, alias="DUYAI_WEBHOOK_MAX_AGE_SECONDS", ge=30, le=3600)
    secret_key: str = Field(..., alias="DUYAI_SECRET_KEY")  # ký cookie phiên
    master_key: str = Field(..., alias="DUYAI_MASTER_KEY")  # Fernet key, mã hóa token/API key
    cookie_secure: bool = Field(False, alias="DUYAI_COOKIE_SECURE")
    # "lax" khi DuyAI và Chatwoot cùng tên miền gốc; "none" (bắt buộc HTTPS) khi khác tên miền
    cookie_samesite: str = Field("lax", alias="DUYAI_COOKIE_SAMESITE")
    session_hours: int = Field(12, alias="DUYAI_SESSION_HOURS")

    # --- Chatwoot ---
    chatwoot_internal_url: str = Field("http://rails:3000", alias="CHATWOOT_INTERNAL_URL")
    chatwoot_public_url: str = Field("http://localhost:3000", alias="CHATWOOT_PUBLIC_URL")
    attachment_allowed_hosts: str = Field("", alias="DUYAI_ATTACHMENT_ALLOWED_HOSTS")

    # --- Lưu trữ ---
    database_url: str = Field(..., alias="DUYAI_DATABASE_URL")
    # Tài khoản DB "chủ sở hữu" dùng để chạy migration (RLS áp dụng cho tài khoản ứng dụng)
    database_admin_url: str | None = Field(None, alias="DUYAI_DATABASE_ADMIN_URL")
    redis_url: str = Field("redis://redis:6379/5", alias="DUYAI_REDIS_URL")
    upload_dir: str = Field("/data/uploads", alias="DUYAI_UPLOAD_DIR")
    max_upload_mb: int = Field(25, alias="DUYAI_MAX_UPLOAD_MB")

    # --- Mô hình AI (lớp Model Provider) ---
    llm_provider: str = Field("openai_compat", alias="LLM_PROVIDER")  # openai_compat | anthropic | fake
    llm_base_url: str = Field("https://api.openai.com/v1", alias="LLM_BASE_URL")
    llm_api_key: str = Field("", alias="LLM_API_KEY")
    llm_model: str = Field("gpt-4o-mini", alias="LLM_MODEL")
    llm_vision_model: str = Field("", alias="LLM_VISION_MODEL")  # rỗng = dùng LLM_MODEL
    llm_timeout_s: int = Field(60, alias="LLM_TIMEOUT_S")
    embed_provider: str = Field("openai_compat", alias="EMBED_PROVIDER")  # openai_compat | none | fake
    embed_base_url: str = Field("", alias="EMBED_BASE_URL")  # rỗng = LLM_BASE_URL
    embed_api_key: str = Field("", alias="EMBED_API_KEY")  # rỗng = LLM_API_KEY
    embed_model: str = Field("text-embedding-3-small", alias="EMBED_MODEL")
    embed_dim: int = Field(1536, alias="EMBED_DIM")
    # Giá (USD / 1 triệu token) để ước tính chi phí: {"model": [input, output]}
    model_prices_json: str = Field(
        '{"gpt-4o-mini": [0.15, 0.6], "text-embedding-3-small": [0.02, 0]}',
        alias="MODEL_PRICES_JSON",
    )
    ocr_enabled: bool = Field(True, alias="OCR_ENABLED")  # Tesseract dự phòng khi không có vision

    # --- Xử lý tin nhắn ---
    debounce_seconds: float = Field(4.0, alias="DUYAI_DEBOUNCE_SECONDS")
    worker_poll_seconds: float = Field(0.5, alias="DUYAI_WORKER_POLL_SECONDS")
    max_auto_replies_per_hour: int = Field(30, alias="DUYAI_MAX_AUTO_REPLIES_PER_HOUR")

    # Quản trị hệ thống (cấp gói, xem toàn hệ thống). Danh sách email, phân tách bằng dấu phẩy.
    super_admin_emails: str = Field("", alias="DUYAI_SUPER_ADMIN_EMAILS")

    @property
    def model_prices(self) -> dict[str, list[float]]:
        try:
            return json.loads(self.model_prices_json)
        except json.JSONDecodeError:
            return {}

    @property
    def super_admins(self) -> set[str]:
        return {e.strip().lower() for e in self.super_admin_emails.split(",") if e.strip()}

    @property
    def attachment_allowed_host_set(self) -> set[str]:
        hosts = {
            h for h in (hostname_from_url(self.chatwoot_internal_url), hostname_from_url(self.chatwoot_public_url)) if h
        }
        for raw in self.attachment_allowed_hosts.split(","):
            if "://" in raw:
                continue
            h = normalize_hostname(raw)
            if h:
                hosts.add(h)
        return hosts


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]


def reset_settings_cache() -> None:
    get_settings.cache_clear()
