"""Ghi và tổng hợp lịch sử lượt gọi /v1 cho trang Model và trang API key.

Mỗi lượt gọi luôn được ghi giờ, key, model, bản model, địa chỉ, thời gian chạy và kết quả. Nội dung request, response chỉ ghi khi key bật
"lưu nội dung", vì đó là văn bản của hệ thống khác; ghi rồi thì giữ KEEP_DAYS ngày. Ảnh trong request thay bằng một chuỗi giữ chỗ: ảnh
trang chiếm vài MB mỗi lượt mà xem lại thì cần chữ hơn.
"""
import json
import math
import re
import statistics
import threading
import time

from . import releases, store
from .access import DAY, VN, day_start

KEEP_DAYS = 7
MAX_CONTENT = 400_000  # ký tự mỗi bên; dài hơn thì cắt
PERIODS = {"today": 1, "7d": 7, "30d": 30}
STRANGER = "?"  # key_id của lượt gọi sai key
_stranger = {"minute": 0, "count": 0}
_guard = threading.Lock()


def _strip_images(value):
    if isinstance(value, dict):
        return {k: _strip_images(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_strip_images(v) for v in value]
    if isinstance(value, str) and value.startswith("data:") and ";base64," in value[:80]:
        return value.split(",", 1)[0] + f",<ảnh {len(value) * 3 // 4 // 1024} KB>"
    return value


def record(key_id: str, model: str, started: float, status: int, ip: str = "", note: str | None = None, request: dict | None = None,
           response=None) -> int:
    version = (releases.active(model) or {}).get("version")
    call_id = store.add_call(key_id, model, round((time.time() - started) * 1000), status, version, ip or None, note)
    key = store.get_key(key_id) if key_id not in ("env", STRANGER) else None
    if key and key["keep_content"] and request is not None:
        text = json.dumps(_strip_images(request), ensure_ascii=False)
        answer = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)
        store.add_content(call_id, text[:MAX_CONTENT], (answer or "")[:MAX_CONTENT])
    return call_id


def clean() -> int:
    """Xoá nội dung quá KEEP_DAYS ngày, trả số lượt đã xoá."""
    return store.drop_contents(time.time() - KEEP_DAYS * DAY)


def keep_clean() -> None:
    """Dọn mỗi giờ trên luồng nền, để key ngừng gọi hay đã tắt lưu nội dung thì phần đã lưu vẫn mất đúng hạn."""
    def loop() -> None:
        while True:
            clean()
            time.sleep(3600)
    threading.Thread(target=loop, daemon=True).start()


def record_stranger(token: str, ip: str) -> None:
    """Lượt gọi sai key: ghi vài ký tự đầu để nhận ra key cũ hay gõ nhầm. Tối đa 30 dòng mỗi phút, để ai đó dò key không làm đầy ổ."""
    minute = int(time.time() // 60)
    with _guard:
        if _stranger["minute"] != minute:
            _stranger.update(minute=minute, count=0)
        _stranger["count"] += 1
        if _stranger["count"] > 30:
            return
    shown = f"{token[:9]}…" if len(token) > 12 else "trống" if not token else "quá ngắn"
    store.add_call(STRANGER, "", 0, 401, None, ip or None, shown)


def since_of(period: str, now: float | None = None) -> float:
    return day_start(now) - (PERIODS[period] - 1) * DAY


def _summary(rows: list[dict]) -> dict:
    """p95_ms là thời gian mà ít nhất 95% lượt chạy xong trong khoảng ấy; có dưới 20 lượt thì đó là lượt lâu nhất."""
    ok = sorted(row["ms"] for row in rows if row["status"] < 400)
    return {"calls": len(rows), "errors": sum(row["status"] >= 500 for row in rows), "rejected": sum(400 <= row["status"] < 500 for row in rows),
            "mean_ms": round(statistics.fmean(ok)) if ok else None, "p95_ms": ok[math.ceil(0.95 * len(ok)) - 1] if ok else None,
            "max_ms": ok[-1] if ok else None, "last": rows[-1]["ts"] if rows else None}


def _buckets(rows: list[dict], period: str) -> list[dict]:
    """Số lượt theo giờ (hôm nay) hay theo ngày. bad: lượt hỏng hay bị từ chối."""
    start = since_of(period)
    size, count = (3600, 24) if period == "today" else (DAY, PERIODS[period])
    out = [{"ts": start + i * size, "calls": 0, "bad": 0} for i in range(count)]
    for row in rows:
        i = int((row["ts"] - start) // size)
        if 0 <= i < count:
            out[i]["calls"] += 1
            out[i]["bad"] += row["status"] >= 400
    return out


def stats(period: str, model: str | None = None, key_id: str | None = None) -> dict:
    """Số liệu của một khoảng thời gian: tổng, theo giờ hay ngày, theo model, theo key, năm lượt chậm nhất."""
    rows = store.calls_between(since_of(period), model=model, key_id=key_id)
    models, keys, ips = {}, {}, set()
    for row in rows:
        if row["model"]:
            models.setdefault(row["model"], []).append(row)
        keys.setdefault(row["key_id"], []).append(row)
        if row["ip"]:
            ips.add(row["ip"])
    slow = sorted((row for row in rows if row["status"] < 400), key=lambda row: -row["ms"])[:5]
    return {**_summary(rows), "period": period, "buckets": _buckets(rows, period), "models": {k: _summary(v) for k, v in models.items()},
            "keys": {k: _summary(v) for k, v in keys.items()}, "slowest": [{k: row[k] for k in ("id", "ts", "key_id", "model", "ms")} for row in slow],
            "ips": len(ips)}


def key_names() -> dict[str, str]:
    return {"env": "Cấu hình máy chủ", STRANGER: "Key lạ", **{key["id"]: key["name"] for key in store.list_keys(revoked=True)}}


def csv(rows: list[dict]) -> str:
    """Bảng lượt gọi để mở bằng Excel: có BOM để Excel nhận ra UTF-8. Ô mở đầu bằng = + - @ thì thêm dấu nháy, để Excel không coi là công thức."""
    names = key_names()

    def cell(value) -> str:
        text = "" if value is None else str(value)
        if re.match(r"[=+\-@]", text) and not re.fullmatch(r"-?[\d.]+", text):
            text = "'" + text
        return '"' + text.replace('"', '""') + '"'
    lines = [",".join(map(cell, ("Mã", "Lúc", "Model", "Bản", "Key", "Gọi từ", "Thời gian (ms)", "Mã kết quả", "Ghi chú")))]
    for row in rows:
        at = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(row["ts"] + VN))
        lines.append(",".join(map(cell, (row["id"], at, row["model"], row["version"], names.get(row["key_id"], "key đã xoá"), row["ip"], row["ms"],
                                         row["status"], row["note"]))))
    return "\ufeff" + "\r\n".join(lines) + "\r\n"
