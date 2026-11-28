"""GPU worker: chạy trên máy có GPU, tự hỏi máy chủ Trát để nhận việc fine-tune và chấm điểm, xong thì gửi kết quả
về.

    python tools/gpu_worker.py

Cấu hình trong .env của máy này (chép từ .env.example):
    TRAT_SERVER_URL     địa chỉ máy chủ Trát, ví dụ https://trat.example.com
    TRAT_WORKER_TOKEN   token khớp với biến cùng tên trên máy chủ
    TRAT_WORKER_NAME    tên hiện ở trang Hàng chờ; để trống thì lấy tên máy

Mỗi việc chạy trong thư mục .worker/<id>: tải dataset về, gọi scripts.finetune hay scripts.score như khi chạy ở máy
này, mỗi vài giây gửi log lên, xong thì gửi kết quả và xoá thư mục. API phía máy chủ ghi ở server/worker.py.
"""
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = ROOT / ".worker"
POLL = 10


def load_env() -> None:
    env = ROOT / ".env"
    if env.exists():
        for line in env.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.strip().startswith("#") and value.strip():
                os.environ.setdefault(key.strip(), value.strip())


def call(method: str, path: str, data: bytes | None = None, timeout: int = 60):
    request = urllib.request.Request(os.environ["TRAT_SERVER_URL"].rstrip("/") + path, data=data, method=method,
                                     headers={"Authorization": f"Bearer {os.environ['TRAT_WORKER_TOKEN']}",
                                              "Content-Type": "application/json" if method == "POST" else
                                              "application/octet-stream"})
    return urllib.request.urlopen(request, timeout=timeout)


def post_json(path: str, body: dict):
    with call("POST", path, json.dumps(body).encode()) as response:
        return response.status, response.read()


def log(message: str) -> None:
    print(time.strftime("%H:%M:%S"), message, flush=True)


def fetch_weights(job: dict) -> Path:
    """Weights của model cần chấm. Mỗi lần train xong máy chủ xếp bốn việc chấm cùng một model, nên giữ bản đã tải
    trong .worker/cache, cùng cỡ thì dùng lại thay vì tải lại 85 MB."""
    local = WORK / "cache" / job["weights"]
    if not local.exists() or local.stat().st_size != job["weights_size"]:
        local.parent.mkdir(parents=True, exist_ok=True)
        with call("GET", f"/api/worker/jobs/{job['id']}/weights", timeout=600) as response:
            local.write_bytes(response.read())
    return local


def execute(job: dict, command: list[str], cwd: Path) -> int:
    """Chạy lệnh, năm giây gửi log lên một lần; máy chủ báo người dùng bấm Dừng thì tắt tiến trình."""
    # PYTHONPATH để import được trat/ và scripts/ khi chạy trong thư mục của việc
    env = {**os.environ, "PYTHONPATH": str(ROOT), "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
    process = subprocess.Popen(command, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    pending, lock, stop = [], threading.Lock(), threading.Event()

    def read():
        for raw in iter(process.stdout.readline, b""):
            with lock:
                pending.append(raw.decode("utf-8", errors="replace"))

    reader = threading.Thread(target=read, daemon=True)
    reader.start()

    last = [time.time()]

    def flush() -> None:
        with lock:
            text, pending[:] = "".join(pending), []
        # VietOCR 50 iter mới in một dòng, có lúc hơn 10 phút; không có log mới thì mỗi phút vẫn gửi một lần rỗng để
        # máy chủ biết worker còn sống (server/worker.py coi việc im lặng quá 10 phút là hỏng)
        if not text and time.time() - last[0] < 60:
            return
        last[0] = time.time()
        try:
            with call("POST", f"/api/worker/jobs/{job['id']}/log", text.encode("utf-8")) as response:
                if json.loads(response.read()).get("stop"):
                    stop.set()
        except (urllib.error.URLError, TimeoutError) as error:
            with lock:
                pending.insert(0, text)  # mạng chập chờn thì giữ log lại gửi lần sau
            log(f"chưa gửi được log: {error}")

    while process.poll() is None:
        time.sleep(5)
        flush()
        if stop.is_set():
            log("người dùng bấm Dừng trên web, tắt tiến trình")
            process.kill()
    reader.join(timeout=10)
    flush()
    return process.returncode


def run(job: dict) -> None:
    folder = WORK / job["id"]
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    with call("GET", f"/api/worker/jobs/{job['id']}/bundle", timeout=600) as response:
        tarfile.open(fileobj=io.BytesIO(response.read())).extractall(folder, filter="data")
    if job.get("kind") == "score":
        command = [sys.executable, "-m", "scripts.score", str(folder / job["set"]), "--root", str(folder / job["root"]),
                   "--device", "cuda:0", "--quiet"]
        if job["weights"]:
            command += ["--weights", str(fetch_weights(job))]
        log(job["name"])
        code = execute(job, command, folder)
    else:
        export = folder / "out" / "model.pth"
        command = [sys.executable, "-m", "scripts.finetune", "--root", str(folder),
                   "--train", str(folder / job["train"]), "--val", str(folder / job["val"]),
                   "--iters", str(job["iters"]), "--lr", str(job["lr"]), "--batch-size", str(job["batch_size"]),
                   "--name", job["name"], "--export", str(export)]
        log(f"train {job['name']}: {job['iters']} iter")
        # chạy trong thư mục của việc để LMDB tạm (train_<tên>, valid_<tên>) nằm ở đó
        code = execute(job, command, folder)
        if code == 0 and export.exists():
            for local, remote in ((export, "model.pth"), (export.with_suffix(".log"), "train.log")):
                if local.exists():
                    with local.open("rb") as file:
                        call("PUT", f"/api/worker/jobs/{job['id']}/files/{remote}", file.read(), timeout=600).close()
    _, body = post_json(f"/api/worker/jobs/{job['id']}/finish", {"returncode": code})
    log(f"xong {job['name']}: {json.loads(body)['status']}")
    shutil.rmtree(folder, ignore_errors=True)


def main() -> None:
    load_env()
    for name in ("TRAT_SERVER_URL", "TRAT_WORKER_TOKEN"):
        if not os.environ.get(name):
            raise SystemExit(f"thiếu {name} trong .env")
    worker = os.environ.get("TRAT_WORKER_NAME") or platform.node()
    log(f"worker {worker} hỏi {os.environ['TRAT_SERVER_URL']} mỗi {POLL} giây")
    while True:
        try:
            status, body = post_json("/api/worker/claim", {"worker": worker})
            if status == 200:
                job = json.loads(body)
                try:
                    run(job)
                except Exception as error:  # lỗi giữa chừng: báo hỏng để việc không treo ở trạng thái đang chạy
                    log(f"việc {job['name']} hỏng: {error!r}")
                    try:
                        post_json(f"/api/worker/jobs/{job['id']}/finish", {"returncode": -1})
                    except Exception:
                        pass
                continue
        except urllib.error.HTTPError as error:
            log(f"máy chủ trả {error.code}: {error.read()[:200]!r}")
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            log(f"không gọi được máy chủ: {error}")
        time.sleep(POLL)


if __name__ == "__main__":
    main()
