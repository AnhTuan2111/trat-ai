"""Đăng nhập cho web lab và token cho GPU worker.

Tài khoản và khoá lấy từ biến môi trường, không ghi trong repo:
    TRAT_ADMIN_USER, TRAT_ADMIN_PASSWORD   một tài khoản duy nhất; để trống mật khẩu thì tắt đăng nhập (chạy ở máy cá nhân)
    TRAT_SECRET                            khoá ký cookie phiên; đổi khoá thì mọi người phải đăng nhập lại
    TRAT_WORKER_TOKEN                      token GPU worker gửi trong header Authorization: Bearer <token>
    TRAT_API_TOKEN                         API key của hệ thống gọi provider /v1 (server/provider.py)

Cookie phiên là "<tên>.<hạn>.<chữ ký HMAC>", không lưu gì ở máy chủ. Trình duyệt gửi cookie theo mọi request cùng
domain, kể cả thẻ <img>, nên ảnh trang và ảnh dòng chữ dưới /api cũng được bảo vệ.
"""
import hashlib
import hmac
import os
import secrets
import time

from fastapi import Request
from fastapi.responses import JSONResponse

COOKIE = "trat_session"
LIFETIME = 30 * 24 * 3600


def _env(name: str) -> str:
    return os.environ.get(name, "").strip()


def enabled() -> bool:
    return bool(_env("TRAT_ADMIN_PASSWORD"))


def _secret() -> bytes:
    # thiếu TRAT_SECRET thì sinh khoá ngẫu nhiên: vẫn an toàn, chỉ là khởi động lại máy chủ thì phải đăng nhập lại
    global _fallback
    value = _env("TRAT_SECRET")
    if value:
        return value.encode()
    if not _fallback:
        _fallback = secrets.token_bytes(32)
    return _fallback


_fallback = b""


def _sign(text: str) -> str:
    return hmac.new(_secret(), text.encode(), hashlib.sha256).hexdigest()


def check_password(username: str, password: str) -> bool:
    user_ok = hmac.compare_digest(username.encode(), _env("TRAT_ADMIN_USER").encode() or b"admin")
    password_ok = hmac.compare_digest(password.encode(), _env("TRAT_ADMIN_PASSWORD").encode())
    return enabled() and user_ok and password_ok


def make_cookie(username: str) -> str:
    text = f"{username}.{int(time.time()) + LIFETIME}"
    return f"{text}.{_sign(text)}"


def session_user(request: Request) -> str | None:
    value = request.cookies.get(COOKIE, "")
    parts = value.rsplit(".", 2)
    if len(parts) != 3:
        return None
    username, expires, signature = parts
    if not hmac.compare_digest(signature, _sign(f"{username}.{expires}")):
        return None
    if not expires.isdigit() or int(expires) < time.time():
        return None
    return username


def _bearer(request: Request, name: str) -> bool:
    token = _env(name)
    header = request.headers.get("authorization", "")
    return bool(token) and hmac.compare_digest(header.encode(), f"Bearer {token}".encode())


def is_worker(request: Request) -> bool:
    return _bearer(request, "TRAT_WORKER_TOKEN")


def is_api_client(request: Request) -> bool:
    return _bearer(request, "TRAT_API_TOKEN")


def is_https(request: Request) -> bool:
    # sau reverse proxy, request tới máy chủ là HTTP; proxy ghi giao thức gốc vào X-Forwarded-Proto
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


async def guard(request: Request, call_next):
    """Middleware: mọi đường /api cần phiên đăng nhập, trừ /api/auth và /api/health (healthcheck của Docker và job
    deploy gọi, không có cookie); /api/worker chỉ nhận token của worker; /v1 (provider) chỉ nhận
    TRAT_API_TOKEN."""
    path = request.url.path
    if path.startswith("/v1/"):
        if not is_api_client(request):
            return JSONResponse({"error": {"message": "sai API key của Trát", "type": "invalid_api_key"}}, status_code=401)
    elif path.startswith("/api/worker/"):
        if not is_worker(request):
            return JSONResponse({"detail": "sai token của GPU worker"}, status_code=401)
    elif enabled() and path.startswith("/api/") and not path.startswith("/api/auth/") and path != "/api/health":
        if not session_user(request):
            return JSONResponse({"detail": "chưa đăng nhập"}, status_code=401)
    return await call_next(request)
