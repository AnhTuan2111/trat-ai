"""Lưu tệp đã thả lên, lịch sử chạy và cài đặt vào SQLite trong app_data/. Không cần máy chủ database riêng."""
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
        create table if not exists runs (
            id text primary key, file_id text, file_name text, page integer, task text, model text,
            seconds real, summary text, result text, created real);
        create table if not exists settings (key text primary key, value text);
        create table if not exists jobs (id text primary key, created real, status text, data text);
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


def add_run(run: dict) -> None:
    with _lock:
        _db.execute("insert into runs values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (run["id"], run["file_id"], run["file_name"], run["page"], run["task"], run["model"],
                     run["seconds"], run["summary"], json.dumps(run, ensure_ascii=False), run["created"]))
        _db.commit()


def list_runs(limit: int = 200) -> list[dict]:
    rows = _all("select id, file_id, file_name, page, task, model, seconds, summary, created from runs "
                "order by created desc limit ?", (limit,))
    return [dict(row) for row in rows]


def get_run(run_id: str) -> dict | None:
    row = _one("select result from runs where id = ?", (run_id,))
    return json.loads(row["result"]) if row else None


def count(table: str) -> int:
    return _one(f"select count(*) from {table}")[0]


def get_setting(key: str, default: str | None = None) -> str | None:
    row = _one("select value from settings where key = ?", (key,))
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with _lock:
        _db.execute("insert into settings values (?, ?) on conflict(key) do update set value = excluded.value", (key, value))
        _db.commit()


def save_job(job: dict) -> None:
    with _lock:
        _db.execute("insert into jobs values (?, ?, ?, ?) on conflict(id) do update set status = excluded.status, "
                    "data = excluded.data", (job["id"], job["created"], job["status"], json.dumps(job, ensure_ascii=False)))
        _db.commit()


def get_job(job_id: str) -> dict | None:
    row = _one("select data from jobs where id = ?", (job_id,))
    return json.loads(row["data"]) if row else None


def list_jobs(limit: int = 300) -> list[dict]:
    return [json.loads(row["data"]) for row in _all("select data from jobs order by created desc limit ?", (limit,))]
