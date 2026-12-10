"""Lưu tệp đã thả lên, cài đặt, API key và lịch sử gọi /v1 vào SQLite trong app_data/. Không cần máy chủ database riêng."""
import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "app_data"
FILES = DATA / "files"

# FastAPI chạy các hàm đồng bộ trên nhiều luồng mà cả máy chủ dùng chung một kết nối SQLite. Hai luồng cùng đọc một lúc
# trên một kết nối thì sqlite3 báo lỗi (trang tải song song /api/jobs và /api/labels ra 500), nên đọc cũng đi qua khoá.
_lock = threading.RLock()


def _connect() -> sqlite3.Connection:
    DATA.mkdir(exist_ok=True)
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
    """)
    return connection


_db = _connect()


def _all(sql: str, args: tuple = ()) -> list[sqlite3.Row]:
    with _lock:
        return _db.execute(sql, args).fetchall()


def _one(sql: str, args: tuple = ()) -> sqlite3.Row | None:
    with _lock:
        return _db.execute(sql, args).fetchone()


def new_id() -> str:
    return uuid.uuid4().hex[:12]


def add_file(file_id: str, name: str, kind: str, pages: int, size: int, has_text: bool) -> dict:
    with _lock:
        _db.execute("insert into files values (?, ?, ?, ?, ?, ?, ?)",
                    (file_id, name, kind, pages, size, int(has_text), time.time()))
        _db.commit()
    return get_file(file_id)


def get_file(file_id: str) -> dict | None:
    row = _one("select * from files where id = ?", (file_id,))
    return dict(row) if row else None


def list_files() -> list[dict]:
    return [dict(row) for row in _all("select * from files order by created desc")]


def delete_file(file_id: str) -> None:
    with _lock:
        _db.execute("delete from files where id = ?", (file_id,))
        _db.commit()


def get_setting(key: str, default: str | None = None) -> str | None:
    row = _one("select value from settings where key = ?", (key,))
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with _lock:
        _db.execute("insert into settings values (?, ?) on conflict(key) do update set value = excluded.value", (key, value))
        _db.commit()


# ---- API key của bên gọi /v1 và lịch sử gọi. Chỉ lưu bản băm SHA-256 của key; key gốc hiện một lần lúc tạo.

def add_key(key_id: str, name: str, prefix: str, digest: str) -> dict:
    with _lock:
        _db.execute("insert into api_keys values (?, ?, ?, ?, ?, null)", (key_id, name, prefix, digest, time.time()))
        _db.commit()
    return next(k for k in list_keys() if k["id"] == key_id)


def find_key(digest: str) -> dict | None:
    row = _one("select * from api_keys where hash = ? and revoked is null", (digest,))
    return dict(row) if row else None


def revoke_key(key_id: str) -> bool:
    with _lock:
        changed = _db.execute("update api_keys set revoked = ? where id = ? and revoked is null", (time.time(), key_id)).rowcount
        _db.commit()
    return bool(changed)


def list_keys() -> list[dict]:
    """Key còn dùng được, kèm số lần gọi và lần gọi gần nhất; key thu hồi thì ẩn."""
    rows = _all("select k.id, k.name, k.prefix, k.created, count(c.id) as calls, max(c.ts) as last_used "
                "from api_keys k left join api_calls c on c.key_id = k.id where k.revoked is null "
                "group by k.id order by k.created desc")
    return [dict(row) for row in rows]


def key_usage(key_id: str) -> dict:
    row = _one("select count(*) as calls, max(ts) as last_used from api_calls where key_id = ?", (key_id,))
    return dict(row)


def add_call(key_id: str, model: str, ms: int, status: int) -> None:
    with _lock:
        _db.execute("insert into api_calls (ts, key_id, model, ms, status) values (?, ?, ?, ?, ?)",
                    (time.time(), key_id, model, ms, status))
        _db.commit()


def calls(model: str, since: float) -> list[dict]:
    rows = _all("select ts, ms, status from api_calls where model = ? and ts >= ? order by ts", (model, since))
    return [dict(row) for row in rows]


def key_calls(since: float) -> list[dict]:
    """Các lần gọi từ since, kèm key, cho cột tần suất sử dụng của từng key (issue #40)."""
    rows = _all("select ts, key_id, status from api_calls where ts >= ? order by ts", (since,))
    return [dict(row) for row in rows]


def recent_calls(limit: int) -> list[dict]:
    """Các lần gọi gần nhất kèm tên key; key cấu hình máy chủ (env) và key đã xoá không có tên trong bảng api_keys."""
    rows = _all("select c.ts, c.key_id, k.name, c.model, c.ms, c.status from api_calls c "
                "left join api_keys k on k.id = c.key_id order by c.ts desc limit ?", (limit,))
    return [dict(row) for row in rows]
