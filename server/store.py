"""Lưu tệp đã thả lên, các lần chạy thử, cài đặt, API key và lịch sử gọi /v1 vào SQLite trong app_data/. Không cần máy chủ database riêng.

Bảng nào thêm cột sau khi đã có dữ liệu thì khai cột mới ở COLUMNS: máy chủ tự thêm lúc khởi động, dòng cũ mang giá trị mặc định.
Cụm còn một bảng `runs` của bản trước 29/11/2026, khác khuôn, nên lần chạy thử nằm ở bảng `trials`.
"""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

from trat import HOME, ROOT  # noqa: F401  ROOT: nơi khác lấy từ đây

DATA = HOME / "app_data"
FILES = DATA / "files"

# FastAPI chạy các hàm đồng bộ trên nhiều luồng mà cả máy chủ dùng chung một kết nối SQLite. Hai luồng cùng đọc một lúc
# trên một kết nối thì sqlite3 báo lỗi (trang web tải song song nhiều API thì ra 500), nên đọc cũng đi qua khoá.
_lock = threading.RLock()

COLUMNS = {
    "api_calls": {"version": "text", "ip": "text", "note": "text"},
    # models: JSON danh sách model được gọi, null là mọi model; ips: JSON danh sách địa chỉ hay dải địa chỉ, null là mọi nơi.
    # old_hash, old_until: chuỗi key trước khi đổi, còn dùng được tới old_until để ứng dụng kịp thay
    "api_keys": {"models": "text", "daily_limit": "integer", "expires": "real", "ips": "text", "keep_content": "integer default 0",
                 "paused": "real", "old_hash": "text", "old_until": "real"},
}


def _connect() -> sqlite3.Connection:
    DATA.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DATA / "app.db", check_same_thread=False)
    connection.row_factory = sqlite3.Row
    connection.executescript("""
        create table if not exists files (
            id text primary key, name text, kind text, pages integer, size integer, has_text integer, created real);
        create table if not exists settings (key text primary key, value text);
        create table if not exists api_keys (
            id text primary key, name text, prefix text, hash text unique, created real, revoked real);
        create table if not exists api_calls (
            id integer primary key autoincrement, ts real, key_id text, model text, ms integer, status integer);
        create index if not exists api_calls_ts on api_calls (ts);
        create table if not exists api_contents (call_id integer primary key, created real, request text, response text);
        create table if not exists inputs (id text primary key, model text, name text, data text, created real, updated real);
        create table if not exists trials (
            id text primary key, model text, file_id text, input_id text, version text, created real, ms integer, status text,
            error text, result text);
        create index if not exists trials_file on trials (file_id, model);
        create index if not exists trials_input on trials (input_id);
        create table if not exists marks (
            trial_id text, key text, verdict text, value text, created real, primary key (trial_id, key));
    """)
    for table, columns in COLUMNS.items():
        have = {row["name"] for row in connection.execute(f"pragma table_info({table})")}
        for name, kind in columns.items():
            if name not in have:
                connection.execute(f"alter table {table} add column {name} {kind}")
    connection.commit()
    return connection


_db = _connect()


def _all(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return _db.execute(sql, args).fetchall()


def _one(sql: str, args: tuple = ()) -> sqlite3.Row | None:
    with _lock:
        return _db.execute(sql, args).fetchone()


def _run(sql: str, args: tuple = ()) -> sqlite3.Cursor:
    with _lock:
        cursor = _db.execute(sql, args)
        _db.commit()
        return cursor


def new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---- tệp

def add_file(file_id: str, name: str, kind: str, pages: int, size: int, has_text: bool) -> dict:
    _run("insert into files values (?, ?, ?, ?, ?, ?, ?)", (file_id, name, kind, pages, size, int(has_text), time.time()))
    return get_file(file_id)


def get_file(file_id: str) -> dict | None:
    row = _one("select * from files where id = ?", (file_id,))
    return dict(row) if row else None


def list_files() -> list[dict]:
    return [dict(row) for row in _all("select * from files order by created desc")]


def rename_file(file_id: str, name: str) -> dict:
    _run("update files set name = ? where id = ?", (name, file_id))
    return get_file(file_id)


def delete_file(file_id: str) -> None:
    for trial in _all("select id from trials where file_id = ?", (file_id,)):
        delete_trial(trial["id"])
    _run("delete from files where id = ?", (file_id,))


# ---- cài đặt: khuôn biểu mẫu, danh mục, tiêu chí tra cứu, công cụ của trang Chạy thử và model đang tạm dừng, mỗi thứ một khoá JSON

def get_setting(key: str, default: str | None = None) -> str | None:
    row = _one("select value from settings where key = ?", (key,))
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    _run("insert into settings values (?, ?) on conflict(key) do update set value = excluded.value", (key, value))


def get_json(key: str, default=None):
    value = get_setting(key)
    return json.loads(value) if value is not None else default


def set_json(key: str, value) -> None:
    set_setting(key, json.dumps(value, ensure_ascii=False))


# ---- đầu vào của các model không đọc tệp: câu hỏi, bản nháp, cuộc trò chuyện, văn bản cần chọn giúp

def add_input(model: str, name: str, data: dict) -> dict:
    input_id = new_id()
    _run("insert into inputs values (?, ?, ?, ?, ?, ?)", (input_id, model, name, json.dumps(data, ensure_ascii=False), time.time(), time.time()))
    return get_input(input_id)


def get_input(input_id: str) -> dict | None:
    row = _one("select * from inputs where id = ?", (input_id,))
    return {**dict(row), "data": json.loads(row["data"])} if row else None


def list_inputs(model: str) -> list[dict]:
    return [dict(row) for row in _all("select id, name, created, updated from inputs where model = ? order by updated desc", (model,))]


def update_input(input_id: str, name: str | None = None, data: dict | None = None) -> dict | None:
    if name is not None:
        _run("update inputs set name = ? where id = ?", (name, input_id))
    if data is not None:
        _run("update inputs set data = ?, updated = ? where id = ?", (json.dumps(data, ensure_ascii=False), time.time(), input_id))
    return get_input(input_id)


def delete_input(input_id: str) -> None:
    for trial in _all("select id from trials where input_id = ?", (input_id,)):
        delete_trial(trial["id"])
    _run("delete from inputs where id = ?", (input_id,))


# ---- lần chạy thử (server/trials.py): kết quả đầy đủ để mở lại và so với lần khác

def add_trial(trial_id: str, model: str, file_id: str | None, input_id: str | None, version: str | None) -> None:
    _run("insert into trials values (?, ?, ?, ?, ?, ?, null, 'running', null, null)", (trial_id, model, file_id, input_id, version, time.time()))


def finish_trial(trial_id: str, status: str, ms: int, result: dict | None = None, error: str | None = None) -> None:
    _run("update trials set status = ?, ms = ?, result = ?, error = ? where id = ?",
         (status, ms, json.dumps(result, ensure_ascii=False) if result is not None else None, error, trial_id))


def update_trial_result(trial_id: str, result: dict) -> None:
    _run("update trials set result = ? where id = ?", (json.dumps(result, ensure_ascii=False), trial_id))


def get_trial(trial_id: str) -> dict | None:
    row = _one("select * from trials where id = ?", (trial_id,))
    if not row:
        return None
    marks = {m["key"]: {"verdict": m["verdict"], "value": m["value"]} for m in _all("select * from marks where trial_id = ?", (trial_id,))}
    return {**dict(row), "result": json.loads(row["result"]) if row["result"] else None, "marks": marks}


TRIAL_HEAD = "id, model, file_id, input_id, version, created, ms, status, error"


def list_trials(model: str | None = None, file_id: str | None = None, input_id: str | None = None) -> list[dict]:
    where, args = ["1 = 1"], []
    for column, value in (("model", model), ("file_id", file_id), ("input_id", input_id)):
        if value is not None:
            where.append(f"{column} = ?")
            args.append(value)
    return [dict(row) for row in _all(f"select {TRIAL_HEAD} from trials where {' and '.join(where)} order by created desc", tuple(args))]


def last_trials(model: str) -> dict[str, dict]:
    """Lần chạy xong gần nhất của model trên từng tệp hay từng đầu vào: {id tệp hay id đầu vào: {created, version, ms}}."""
    rows = _all("select file_id, input_id, created, version, ms from trials where model = ? and result is not null order by created", (model,))
    return {row["file_id"] or row["input_id"]: {"created": row["created"], "version": row["version"], "ms": row["ms"]} for row in rows}


def delete_trial(trial_id: str) -> None:
    _run("delete from marks where trial_id = ?", (trial_id,))
    _run("delete from trials where id = ?", (trial_id,))


def drop_running() -> None:
    """Máy chủ tắt giữa chừng thì lần chạy dở không bao giờ xong; lúc khởi động đánh dấu là đã dừng."""
    _run("update trials set status = 'stopped', error = 'máy chủ khởi động lại giữa chừng' where status = 'running'")


def set_mark(trial_id: str, key: str, verdict: str | None, value: str | None) -> None:
    """Người thử chấm một dòng kết quả: ok, wrong; verdict None là bỏ chấm. value là giá trị sửa lại, nếu có."""
    if verdict is None:
        _run("delete from marks where trial_id = ? and key = ?", (trial_id, key))
    else:
        _run("insert into marks values (?, ?, ?, ?, ?) on conflict(trial_id, key) do update set verdict = excluded.verdict, "
             "value = excluded.value, created = excluded.created", (trial_id, key, verdict, value, time.time()))


# ---- API key của bên gọi /v1. Chỉ lưu bản băm SHA-256 của key; key gốc hiện một lần lúc tạo.

def _key(row: sqlite3.Row) -> dict:
    out = {k: row[k] for k in row.keys() if k not in ("hash", "old_hash")}
    for name in ("models", "ips"):
        out[name] = json.loads(out[name]) if out.get(name) else None
    out["keep_content"] = bool(out.get("keep_content"))
    return out


def add_key(key_id: str, name: str, prefix: str, digest: str, **limits) -> dict:
    _run("insert into api_keys (id, name, prefix, hash, created) values (?, ?, ?, ?, ?)", (key_id, name, prefix, digest, time.time()))
    return update_key(key_id, **limits)


def update_key(key_id: str, **changes) -> dict | None:
    allowed = {"name", "prefix", "hash", *COLUMNS["api_keys"]}
    for name, value in changes.items():
        if name not in allowed:
            raise ValueError(f"key không có cột {name}")
        if name in ("models", "ips"):
            value = json.dumps(value, ensure_ascii=False) if value else None
        _run(f"update api_keys set {name} = ? where id = ?", (int(value) if isinstance(value, bool) else value, key_id))
    return get_key(key_id)


def get_key(key_id: str) -> dict | None:
    row = _one("select * from api_keys where id = ?", (key_id,))
    return _key(row) if row else None


def key_hash(key_id: str) -> str | None:
    row = _one("select hash from api_keys where id = ?", (key_id,))
    return row["hash"] if row else None


def find_key(digest: str) -> dict | None:
    row = _one("select * from api_keys where revoked is null and (hash = ? or (old_hash = ? and old_until > ?))", (digest, digest, time.time()))
    return _key(row) if row else None


def revoke_key(key_id: str) -> bool:
    return bool(_run("update api_keys set revoked = ? where id = ? and revoked is null", (time.time(), key_id)).rowcount)


def list_keys(revoked: bool = False) -> list[dict]:
    """Key còn dùng được, mới tạo trước; revoked=True thì kèm cả key đã thu hồi, để lịch sử lượt gọi vẫn gọi được tên nó."""
    return [_key(row) for row in _all("select * from api_keys" + ("" if revoked else " where revoked is null") + " order by created desc")]


# ---- lịch sử lượt gọi /v1

def add_call(key_id: str, model: str, ms: int, status: int, version: str | None = None, ip: str | None = None, note: str | None = None) -> int:
    return _run("insert into api_calls (ts, key_id, model, ms, status, version, ip, note) values (?, ?, ?, ?, ?, ?, ?, ?)",
                (time.time(), key_id, model, ms, status, version, ip, note)).lastrowid


def add_content(call_id: int, request: str, response: str) -> None:
    _run("insert or replace into api_contents values (?, ?, ?, ?)", (call_id, time.time(), request, response))


def drop_contents(before: float) -> int:
    return _run("delete from api_contents where created < ?", (before,)).rowcount


def get_call(call_id: int) -> dict | None:
    row = _one("select c.*, t.request, t.response from api_calls c left join api_contents t on t.call_id = c.id where c.id = ?", (call_id,))
    return dict(row) if row else None


def calls_between(since: float, until: float | None = None, model: str | None = None, key_id: str | None = None) -> list[dict]:
    where, args = ["ts >= ?"], [since]
    for clause, value in (("ts < ?", until), ("model = ?", model), ("key_id = ?", key_id)):
        if value is not None:
            where.append(clause)
            args.append(value)
    return [dict(row) for row in _all(f"select id, ts, key_id, model, ms, status, ip from api_calls where {' and '.join(where)} order by ts", tuple(args))]


def count_calls(key_id: str, since: float) -> int:
    """Số lượt đã chạy của một key từ since; lượt bị từ chối (4xx) không tính vào giới hạn ngày."""
    return _one("select count(*) as n from api_calls where key_id = ? and ts >= ? and status not between 400 and 499", (key_id, since))["n"]


def last_call(key_id: str) -> float | None:
    return _one("select max(ts) as ts from api_calls where key_id = ?", (key_id,))["ts"]


def search_calls(since: float, model: str | None = None, key_id: str | None = None, status: str | None = None, slower: int | None = None,
                 ip: str | None = None, limit: int = 50, offset: int = 0) -> tuple[int, list[dict]]:
    """(tổng số, một trang) lượt gọi mới nhất trước. status: ok, error (từ 500), rejected (4xx); slower tính bằng mili giây."""
    where, args = ["ts >= ?"], [since]
    for clause, value in (("model = ?", model), ("key_id = ?", key_id), ("ms >= ?", slower), ("ip = ?", ip)):
        if value is not None:
            where.append(clause)
            args.append(value)
    if status:
        where.append({"ok": "status < 400", "error": "status >= 500", "rejected": "status between 400 and 499"}[status])
    rule = " and ".join(where)
    total = _one(f"select count(*) as n from api_calls where {rule}", tuple(args))["n"]
    rows = _all(f"select id, ts, key_id, model, ms, status, version, ip, note from api_calls where {rule} order by ts desc, id desc limit ? offset ?",
                (*args, limit, offset))
    return total, [dict(row) for row in rows]
