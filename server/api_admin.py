"""API của trang Model và trang API key: phiên bản, số liệu, lịch sử lượt gọi, quyền và giới hạn của key.

Ai đăng nhập được vào web đều là quản trị của Trát, nên các đường này không phân quyền thêm; auth.guard chặn người chưa đăng nhập.
"""
import hashlib
import secrets
import time

from fastapi import APIRouter, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel

from . import access, auth, calls, provider, releases, store

router = APIRouter(prefix="/api")
ROTATE_GRACE = 86400  # key cũ còn dùng được một ngày sau khi đổi
PAGE = 50


# ---- model

def _model(name: str) -> dict:
    entry = releases.entry(name)
    return {"id": name, "title": provider.MODELS[name], "pipeline": provider.PIPELINES[name], "active": entry["active"],
            "versions": [{**v, **releases.switchable(name, v)} for v in entry["versions"]], "paused": access.paused_models().get(name)}


def need_model(name: str) -> str:
    if name not in provider.MODELS:
        raise HTTPException(404, f"không có model {name}")
    return name


@router.get("/models")
def list_models():
    return [_model(name) for name in provider.MODELS]


class Active(BaseModel):
    version: str


@router.post("/models/{model}/active")
def switch_version(model: str, body: Active):
    try:
        releases.set_active(need_model(model), body.version)
    except ValueError as problem:
        raise HTTPException(400, str(problem))
    return _model(model)


class Pause(BaseModel):
    paused: bool


@router.post("/models/{model}/pause")
def pause_model(model: str, body: Pause):
    access.set_paused(need_model(model), body.paused)
    return _model(model)


# ---- số liệu và lịch sử lượt gọi

def need_period(period: str) -> str:
    if period not in calls.PERIODS:
        raise HTTPException(400, "khoảng thời gian là today, 7d hay 30d")
    return period


@router.get("/stats")
def stats(period: str = "today", model: str | None = None, key: str | None = None):
    return {**calls.stats(need_period(period), model, key), "names": calls.key_names()}


def _search(period, model, key, status, slower, ip, limit, offset):
    if status not in (None, "ok", "error", "rejected"):
        raise HTTPException(400, "kết quả là ok, error hay rejected")
    return store.search_calls(calls.since_of(need_period(period)), model, key, status, slower, ip, limit, offset)


@router.get("/calls")
def list_calls(period: str = "today", model: str | None = None, key: str | None = None, status: str | None = None, slower: int | None = None,
               ip: str | None = None, page: int = 0):
    total, rows = _search(period, model, key, status, slower, ip, PAGE, max(page, 0) * PAGE)
    return {"total": total, "page": page, "size": PAGE, "rows": rows, "names": calls.key_names()}


@router.get("/calls.csv")
def download_calls(period: str = "today", model: str | None = None, key: str | None = None, status: str | None = None, slower: int | None = None,
                   ip: str | None = None):
    _, rows = _search(period, model, key, status, slower, ip, 100_000, 0)
    return Response(calls.csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="luot-goi.csv"'})


@router.get("/calls/{call_id}")
def get_call(call_id: int):
    row = store.get_call(call_id)
    if not row:
        raise HTTPException(404, "không có lượt gọi này")
    key = store.get_key(row["key_id"]) if row["key_id"] not in ("env", calls.STRANGER) else None
    return {**row, "key": calls.key_names().get(row["key_id"], "key đã xoá"), "keeps_content": bool(key and key["keep_content"])}


# ---- API key

class KeyBody(BaseModel):
    name: str | None = None
    models: list[str] | None = None
    daily_limit: int | None = None
    expires: float | None = None
    ips: list[str] | None = None
    keep_content: bool | None = None
    paused: bool | None = None


def _limits(body: KeyBody) -> dict:
    """Các mục người dùng có gửi, đã kiểm tra. Gửi null ở models, daily_limit, expires, ips là bỏ giới hạn ấy."""
    sent = body.model_dump(exclude_unset=True)
    if "name" in sent:
        sent["name"] = " ".join((sent["name"] or "").split())[:80]
        if not sent["name"]:
            raise HTTPException(400, "đặt tên cho key, ví dụ tên ứng dụng sẽ gọi")
    if sent.get("models") is not None:
        wrong = [m for m in sent["models"] if m not in provider.MODELS]
        if wrong or not sent["models"]:
            raise HTTPException(400, f"không có model {wrong[0]}" if wrong else "key phải được gọi ít nhất một model")
        if len(set(sent["models"])) == len(provider.MODELS):
            sent["models"] = None  # đủ mọi model thì để trống, để model ra sau này key cũng gọi được
    if sent.get("daily_limit") is not None and sent["daily_limit"] < 1:
        raise HTTPException(400, "giới hạn mỗi ngày phải từ 1 lượt")
    if sent.get("ips") is not None:
        try:
            sent["ips"] = access.parse_networks(sent["ips"]) or None
        except ValueError as problem:
            raise HTTPException(400, str(problem))
    if "paused" in sent:
        sent["paused"] = time.time() if sent["paused"] else None
    if sent.get("keep_content") is None:
        sent.pop("keep_content", None)
    return sent


def _view(key: dict) -> dict:
    return {**key, "used_today": store.count_calls(key["id"], access.day_start()), "last_used": store.last_call(key["id"])}


def need_key(key_id: str) -> dict:
    key = store.get_key(key_id)
    if not key or key["revoked"]:
        raise HTTPException(404, "không có key này")
    return key


def _fresh() -> tuple[str, str, str]:
    raw = "trat_" + secrets.token_hex(16)
    return raw, f"{raw[:9]}…{raw[-4:]}", hashlib.sha256(raw.encode()).hexdigest()


@router.get("/keys")
def list_keys():
    server = {"id": "env", "name": "Cấu hình máy chủ", "prefix": "TRAT_API_TOKEN", "enabled": bool(auth.env("TRAT_API_TOKEN")),
              "used_today": store.count_calls("env", access.day_start()), "last_used": store.last_call("env")}
    return {"keys": [_view(key) for key in store.list_keys()], "server": server}


@router.post("/keys")
def create_key(body: KeyBody):
    limits = _limits(body)
    if "name" not in limits:
        raise HTTPException(400, "đặt tên cho key, ví dụ tên ứng dụng sẽ gọi")
    raw, prefix, digest = _fresh()
    name = limits.pop("name")
    return {**_view(store.add_key(store.new_id(), name, prefix, digest, **limits)), "key": raw}


@router.patch("/keys/{key_id}")
def change_key(key_id: str, body: KeyBody):
    need_key(key_id)
    return _view(store.update_key(key_id, **_limits(body)))


@router.post("/keys/{key_id}/rotate")
def rotate_key(key_id: str):
    """Đổi chuỗi key; chuỗi cũ còn dùng được một ngày để ứng dụng kịp thay."""
    need_key(key_id)
    raw, prefix, digest = _fresh()
    changed = store.update_key(key_id, old_hash=store.key_hash(key_id), old_until=time.time() + ROTATE_GRACE, hash=digest, prefix=prefix)
    return {**_view(changed), "key": raw}


@router.delete("/keys/{key_id}")
def revoke_key(key_id: str):
    need_key(key_id)
    store.revoke_key(key_id)
    return {"ok": True}
