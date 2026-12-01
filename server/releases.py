"""Các phiên bản đã phát hành của từng model trat-*, đọc từ model/releases.json (issue #9).

scripts/release.py ghi tệp này mỗi lần phát hành. Mỗi model có danh sách phiên bản và phiên bản đang chạy:

    {"models": {"trat-extract": {"active": "v4", "versions": [
        {"version": "v4", "date": "2026-11-29", "notes": "...",
         "paths": {"type": "releases/trat-extract/v4/type", "fields": "releases/trat-extract/v4/fields"},
         "bench": {"qlvb": {"number": [41, 151], ...}, ...}}]}}}

Model không chấm bằng scripts/bench_doc (trat-ocr, trat-classify) có thêm "scores": danh sách {name, value, detail}, value
là tỉ lệ 0-1, cao là tốt (issue #20). "paths" tính từ thư mục model/. Tệp đổi thì lần đọc sau thấy ngay (so mtime), nên phát hành hay quay lại bản cũ không
cần restart máy chủ; provider.py nạp lại model khi đường dẫn đổi.
"""
import json
import threading
from pathlib import Path

from .store import ROOT

MODEL = ROOT / "model"
PATH = MODEL / "releases.json"
_lock = threading.Lock()
_cache: dict = {"mtime": None, "data": {"models": {}}}


def load() -> dict:
    try:
        mtime = PATH.stat().st_mtime
    except FileNotFoundError:
        return {"models": {}}
    with _lock:
        if _cache["mtime"] != mtime:
            _cache["data"] = json.loads(PATH.read_text(encoding="utf-8"))
            _cache["mtime"] = mtime
        return _cache["data"]


def entry(model: str) -> dict:
    return load().get("models", {}).get(model) or {"active": None, "versions": []}


def active(model: str) -> dict | None:
    item = entry(model)
    return next((v for v in item["versions"] if v["version"] == item["active"]), None)


def path(model: str, name: str) -> Path | None:
    """Thư mục hay tệp `name` của phiên bản đang chạy; None khi model chưa phát hành bản nào có phần đó."""
    version = active(model)
    relative = (version or {}).get("paths", {}).get(name)
    return MODEL / relative if relative else None
