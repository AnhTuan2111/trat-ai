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

from trat import HOME

MODEL = HOME / "model"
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


def files_of(version: dict) -> dict[str, Path]:
    return {name: MODEL / relative for name, relative in (version.get("paths") or {}).items()}


def switchable(model: str, version: dict) -> dict:
    """Bản này có cho chạy lại từ trang Model được không: {can_run, why}. Chỉ bản khác tệp model với bản đang chạy và còn đủ tệp trên ổ mới đổi được."""
    now = active(model)
    if now and version["version"] == now["version"]:
        return {"can_run": False, "why": "đang chạy"}
    files = files_of(version)
    if not files:
        return {"can_run": False, "why": "bản cũ của mã, không có tệp model"}
    if any(not path.exists() for path in files.values()):
        return {"can_run": False, "why": "đã xoá tệp"}
    if model == "trat-chat":
        return {"can_run": False, "why": "phải khởi động lại pod llama.cpp"}
    if now and version.get("paths") == now.get("paths"):
        return {"can_run": False, "why": "cùng tệp với bản đang chạy"}
    return {"can_run": True, "why": None}


def set_active(model: str, name: str) -> None:
    """Cho bản `name` chạy từ lượt gọi kế tiếp. Ghi ra tệp tạm rồi đổi tên, để lượt gọi đang đọc releases.json không gặp tệp ghi dở."""
    data = json.loads(PATH.read_text(encoding="utf-8")) if PATH.exists() else {"models": {}}
    item = data["models"].get(model) or {"versions": []}
    version = next((v for v in item["versions"] if v["version"] == name), None)
    if version is None:
        raise ValueError(f"{model} không có bản {name}")
    state = switchable(model, version)
    if not state["can_run"]:
        raise ValueError(f"không cho chạy {name} được: {state['why']}")
    item["active"] = name
    draft = PATH.with_suffix(".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    draft.replace(PATH)
