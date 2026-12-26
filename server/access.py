"""Quyền và giới hạn của từng API key, model đang tạm dừng, địa chỉ của bên gọi. provider.py hỏi tệp này trước khi chạy một request /v1.

Người quản trị đặt các mức này ở trang API key: model được gọi, số lượt mỗi ngày (tính theo ngày Việt Nam), ngày hết hạn, địa chỉ được
gọi. Key của cấu hình máy chủ (TRAT_API_TOKEN, id "env") không nằm trong database nên không bị giới hạn.
"""
import ipaddress
import os
import time

from fastapi import Request

from . import store

DAY = 86400
VN = 7 * 3600  # ngày tính theo giờ Việt Nam dù máy chủ đặt múi giờ nào


def day_start(now: float | None = None) -> float:
    """0 giờ hôm nay theo giờ Việt Nam."""
    return ((now or time.time()) + VN) // DAY * DAY - VN


def client_ip(request: Request) -> str:
    """Địa chỉ bên gọi. Đứng sau reverse proxy thì kết nối tới từ proxy, địa chỉ thật nằm trong header; header ấy ai cũng tự ghi được, nên
    chỉ tin khi máy chủ khai TRAT_PROXY=1, tức là mọi request đều đi qua proxy của mình."""
    if os.environ.get("TRAT_PROXY", "").strip() == "1":
        forwarded = request.headers.get("x-real-ip") or request.headers.get("x-forwarded-for", "").split(",")[0]
        if forwarded.strip():
            return forwarded.strip()
    return request.client.host if request.client else ""


def parse_networks(items: list[str]) -> list[str]:
    """Các địa chỉ, dải địa chỉ đã chuẩn hoá; sai dạng thì ValueError nói rõ mục nào."""
    out = []
    for item in items:
        item = item.strip()
        if not item:
            continue
        try:
            out.append(str(ipaddress.ip_network(item, strict=False)))
        except ValueError:
            raise ValueError(f"“{item}” không phải địa chỉ IP hay dải địa chỉ")
    return out


def _allowed(ip: str, networks: list[str]) -> bool:
    try:
        address = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(address in ipaddress.ip_network(n) for n in networks)


def paused_models() -> dict[str, float]:
    return store.get_json("models.paused", {})


def set_paused(model: str, paused: bool) -> None:
    state = paused_models()
    if paused:
        state.setdefault(model, time.time())
    else:
        state.pop(model, None)
    store.set_json("models.paused", state)


def check(key_id: str, model: str, ip: str) -> tuple[int, str] | None:
    """(mã lỗi, lời giải thích) khi request không được chạy, None khi được."""
    if model in paused_models():
        return 503, f"{model} đang tạm dừng, người quản trị Trát sẽ cho chạy lại ở trang Model"
    key = store.get_key(key_id) if key_id != "env" else None
    if key is None:
        return None
    if key["paused"]:
        return 403, "key đang bị tạm khoá"
    if key["expires"] and key["expires"] < time.time():
        return 403, "key đã hết hạn"
    if key["ips"] and not _allowed(ip, key["ips"]):
        return 403, f"key không được gọi từ địa chỉ {ip}"
    if key["models"] is not None and model not in key["models"]:
        return 403, f"key không được gọi {model}"
    if key["daily_limit"] and store.count_calls(key_id, day_start()) >= key["daily_limit"]:
        return 429, f"key đã dùng hết {key['daily_limit']} lượt của hôm nay, gọi lại sau 0 giờ"
    return None
