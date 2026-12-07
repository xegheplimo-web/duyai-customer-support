"""Khởi tạo ứng dụng web FastAPI."""
from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.base import BaseHTTPMiddleware

from .. import __version__
from .auth import base_path
from . import api, routes

log = logging.getLogger("duyai")


class SecurityHeaders(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):  # type: ignore[no-untyped-def]
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        if request.url.path.endswith("/panel"):
            # Chỉ Chatwoot (và chính DuyAI) được nhúng tab Trợ lý AI
            from urllib.parse import urlparse
            from ..config import get_settings
            s = get_settings()
            origins = {f"{u.scheme}://{u.netloc}" for u in (urlparse(s.chatwoot_public_url), urlparse(s.public_url)) if u.netloc}
            resp.headers["Content-Security-Policy"] = "frame-ancestors 'self' " + " ".join(sorted(origins))
        else:
            resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        return resp


def create_app() -> FastAPI:
    app = FastAPI(title="DuyAI Customer Support", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
    prefix = base_path()
    app.add_middleware(SecurityHeaders)
    app.mount(f"{prefix}/static", StaticFiles(directory=str(Path(__file__).parent / "static")), name="static")
    app.include_router(routes.router, prefix=prefix)
    app.include_router(api.router, prefix=prefix)
    if prefix:  # kiểm tra sức khỏe luôn có ở gốc (Docker healthcheck, script cài đặt)
        app.add_api_route("/healthz", routes.healthz, methods=["GET"], include_in_schema=False)
        app.add_api_route("/readyz", routes.readyz, methods=["GET"], include_in_schema=False)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):  # type: ignore[no-untyped-def]
        if "/api/" in request.url.path or request.headers.get("accept", "").startswith("application/json"):
            return JSONResponse({"error": exc.detail}, status_code=exc.status_code)
        return HTMLResponse(routes.templates.get_template("error.html").render(
            BASE=prefix, code=exc.status_code, message=exc.detail, version=__version__), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):  # type: ignore[no-untyped-def]
        return JSONResponse({"error": "Dữ liệu gửi lên không hợp lệ", "detail": exc.errors()[:5]}, status_code=422)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # type: ignore[no-untyped-def]
        path = request.url.path
        if "/webhooks/chatwoot/" in path:
            path = path.split("/webhooks/chatwoot/", 1)[0] + "/webhooks/chatwoot/<redacted>"
        log.exception("Lỗi không mong muốn: %s", path)
        return JSONResponse({"error": "Có lỗi xảy ra phía máy chủ. Vui lòng thử lại."}, status_code=500)

    return app
