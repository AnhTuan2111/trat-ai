"""Đăng nhập cho trang web và API key cho bên gọi provider /v1.

Tài khoản và khoá lấy từ biến môi trường, không ghi trong repo:
    TRAT_ADMIN_USER, TRAT_ADMIN_PASSWORD   một tài khoản duy nhất; để trống mật khẩu thì tắt đăng nhập (chạy ở máy cá nhân)
    TRAT_SECRET                            khoá ký cookie phiên; đổi khoá thì mọi người phải đăng nhập lại
    TRAT_API_TOKEN                         API key của cấu hình máy chủ cho /v1 (server/provider.py); không thu hồi
                                           được trên web
Ngoài key đó, /v1 nhận các key tạo trên trang API key: máy chủ chỉ lưu bản băm SHA-256 (bảng api_keys).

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


def env(name: str) -> str:
    return os.environ.get(name, "").strip()


_env = env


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


def api_key_id(request: Request) -> str | None:
    """"env" cho key của cấu hình máy chủ, id của key tạo trên web, hay None khi key sai hoặc đã thu hồi."""
    header = request.headers.get("authorization", "")
    if not header.lower().startswith("bearer "):
        return None
    token = header[7:].strip()
    server_token = _env("TRAT_API_TOKEN")
    if server_token and hmac.compare_digest(token.encode(), server_token.encode()):
        return "env"
    from . import store  # store mở SQLite lúc nhập; nhập ở đây để auth dùng được khi chưa có thư mục app_data
    row = store.find_key(hashlib.sha256(token.encode()).hexdigest()) if token else None
    return row["id"] if row else None


def is_https(request: Request) -> bool:
    # sau reverse proxy, request tới máy chủ là HTTP; proxy ghi giao thức gốc vào X-Forwarded-Proto
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


async def guard(request: Request, call_next):
    """Middleware: mọi đường /api cần phiên đăng nhập, trừ /api/auth và /api/health (healthcheck của Docker và job
    deploy gọi, không có cookie); /v1 (provider) cần API key, id của key ghi vào request.state để provider ghi lịch
    sử gọi."""
    path = request.url.path
    if path.startswith("/v1/"):
        key = api_key_id(request)
        if not key:
            from . import access, calls
            token = request.headers.get("authorization", "")[7:].strip()
            calls.record_stranger(token, access.client_ip(request))
            return JSONResponse({"error": {"message": "sai API key của Trát, hay key đã thu hồi" if token else "thiếu header Authorization: Bearer <key>",
                                           "type": "invalid_api_key", "code": 401}}, status_code=401)
        request.state.api_key = key
    elif enabled() and path.startswith("/api/") and not path.startswith("/api/auth/") and path != "/api/health":
        if not session_user(request):
            return JSONResponse({"detail": "chưa đăng nhập"}, status_code=401)
    return await call_next(request)
