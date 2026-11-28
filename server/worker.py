"""API cho GPU worker: máy có GPU tự hỏi máy chủ để nhận việc fine-tune và chấm điểm, chạy xong gửi kết quả về.

Máy chủ không gọi được vào máy có GPU (laptop nằm sau NAT), nên worker chủ động hỏi, như GitLab Runner hay ClearML
agent; lý do chọn cách này ghi ở docs/decisions/0001-gpu-worker.md. Khi biến TRAT_GPU_WORKER=1, vòng chạy việc nền
của máy chủ (server/jobs.py) bỏ qua việc fine-tune và chấm điểm để chúng chờ worker: chấm 1214 dòng bằng CPU của
máy chủ mất khoảng 20 phút, trên GPU chỉ vài phút.

Một lượt của worker (tools/gpu_worker.py):
    POST /api/worker/claim                 nhận việc cũ nhất đang chờ, hay 204 nếu không có
    GET  /api/worker/jobs/<id>/bundle      tải tệp tar gồm các tệp label của việc và mọi ảnh chúng nhắc tới
    GET  /api/worker/jobs/<id>/weights     tải weights của model cần chấm; worker giữ bản đã tải, cùng cỡ thì dùng
    POST /api/worker/jobs/<id>/log         gửi thêm log; câu trả lời báo worker dừng nếu người dùng bấm Dừng
    PUT  /api/worker/jobs/<id>/files/<tên> gửi model (.pth) và nhật ký train (.log)
    POST /api/worker/jobs/<id>/finish      báo mã thoát; fine-tune thì máy chủ ghi model vào model/vietocr/ rồi xếp
                                           việc chấm điểm; chấm điểm thì máy chủ đọc dòng CER trong log, ghi vào
                                           bảng điểm
"""
import io
import os
import shutil
import tarfile
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel

from . import jobs, store
from .store import DATA, ROOT

router = APIRouter(prefix="/api/worker")
UPLOADS = DATA / "worker"
# worker không gửi gì trong ngần này thì coi như đã chết, việc chuyển sang hỏng
TIMEOUT = 10 * 60
KINDS = ("finetune", "score")


def enabled() -> bool:
    return os.environ.get("TRAT_GPU_WORKER", "").strip() == "1"


def handles(job: dict) -> bool:
    """Việc này để worker nhận, vòng chạy việc nền của máy chủ không chạy nó."""
    return enabled() and job["kind"] in KINDS


class Claim(BaseModel):
    worker: str


class Finish(BaseModel):
    returncode: int


def _job(job_id: str) -> dict:
    job = store.get_job(job_id)
    if not job or job["kind"] not in KINDS or job.get("worker") is None:
        raise HTTPException(404, "không có việc này cho worker")
    return job


def _arg(job: dict, name: str) -> str | None:
    command = job["command"]
    return command[command.index(name) + 1] if name in command else None


def _lists(job: dict) -> list[tuple[str, str]]:
    """Các tệp label của việc, kèm thư mục gốc của đường dẫn ảnh trong tệp đó (tính từ thư mục gốc của repo)."""
    if job["kind"] == "finetune":
        return [(_arg(job, "--train"), "."), (_arg(job, "--val"), ".")]
    return [(job["command"][2], _arg(job, "--root") or ".")]


def _touch(job: dict) -> None:
    # đọc lại trước khi ghi, để không ghi đè trạng thái "stopped" người dùng vừa bấm
    fresh = store.get_job(job["id"]) or job
    store.save_job({**fresh, "heartbeat": time.time()})


@router.post("/claim")
def claim(body: Claim):
    queued = [job for job in store.list_jobs() if job["kind"] in KINDS and job["status"] == "queued"]
    if not queued:
        return Response(status_code=204)
    job = min(queued, key=lambda j: j["created"])
    now = time.time()
    job.update(status="running", started=now, heartbeat=now, worker=body.worker)
    store.save_job(job)
    jobs.LOGS.mkdir(parents=True, exist_ok=True)
    (jobs.LOGS / f"{job['id']}.log").write_text(f"GPU worker {body.worker} nhận việc\n\n", encoding="utf-8")
    if job["kind"] == "score":
        weights = _arg(job, "--weights")
        size = (ROOT / weights).stat().st_size if weights else 0
        return {"id": job["id"], "kind": "score", "name": job["title"], "set": job["command"][2],
                "root": _arg(job, "--root") or ".", "weights": weights, "weights_size": size}
    return {"id": job["id"], "kind": "finetune", "name": job["params"]["name"], "train": _arg(job, "--train"),
            "val": _arg(job, "--val"), "iters": int(job["params"]["iters"]), "lr": float(job["params"]["lr"]),
            "batch_size": int(job["params"]["batch_size"])}


@router.get("/jobs/{job_id}/bundle")
def bundle(job_id: str):
    """Các tệp label của việc và mọi ảnh trong đó, đường dẫn giữ nguyên tính từ thư mục gốc như lệnh gốc dùng."""
    job = _job(job_id)
    paths = set()
    for listed, root in _lists(job):
        paths.add(listed)
        for line in (ROOT / listed).read_text(encoding="utf-8").splitlines():
            if "\t" in line:
                paths.add((Path(root) / line.split("\t", 1)[0]).as_posix())
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for path in sorted(paths):
            source = (ROOT / path).resolve()
            if ROOT in source.parents and source.is_file():
                tar.add(source, arcname=path)
    _touch(job)
    buffer.seek(0)
    return StreamingResponse(buffer, media_type="application/x-tar")


@router.get("/jobs/{job_id}/weights")
def weights(job_id: str):
    path = _arg(_job(job_id), "--weights")
    if not path or not (ROOT / path).is_file():
        raise HTTPException(404, "việc này chấm model gốc, không có weights để tải")
    return FileResponse(ROOT / path)


@router.post("/jobs/{job_id}/log")
async def append_log(job_id: str, request: Request):
    job = _job(job_id)
    text = (await request.body()).decode("utf-8", errors="replace")
    with (jobs.LOGS / f"{job_id}.log").open("a", encoding="utf-8") as file:
        file.write(text)
    stop = job["status"] == "stopped" or job_id in jobs._stopped
    if job["status"] == "failed" and not stop:
        # việc bị coi là hỏng vì worker im lặng lâu (expire) hay vì máy chủ khởi động lại, mà worker vẫn đang chạy nó
        store.save_job({**job, "status": "running", "finished": None})
    _touch(job)
    return {"stop": stop}


@router.put("/jobs/{job_id}/files/{name}")
async def upload(job_id: str, name: str, request: Request):
    job = _job(job_id)
    if name not in ("model.pth", "train.log"):
        raise HTTPException(400, "chỉ nhận model.pth và train.log")
    folder = UPLOADS / job_id
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / name).open("wb") as file:
        async for chunk in request.stream():
            file.write(chunk)
    _touch(job)
    return {"ok": True}


@router.post("/jobs/{job_id}/finish")
def finish(job_id: str, body: Finish):
    job = _job(job_id)
    stopped = job["status"] == "stopped" or job_id in jobs._stopped
    if job["kind"] == "score":
        status = "stopped" if stopped else "done" if body.returncode == 0 else "failed"
        job.update(status=status, finished=time.time(), returncode=body.returncode)
        store.save_job(job)
        jobs.after_worker(job)
        return {"status": status}
    folder = UPLOADS / job_id
    name = jobs._slug(job["params"]["name"])
    model = ROOT / "model" / "vietocr" / f"{name}.pth"
    if body.returncode == 0 and not stopped and (folder / "model.pth").exists():
        model.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(folder / "model.pth", model)
        if (folder / "train.log").exists():
            shutil.move(folder / "train.log", model.with_suffix(".log"))
        status = "done"
    else:
        status = "stopped" if stopped else "failed"
    shutil.rmtree(folder, ignore_errors=True)
    job.update(status=status, finished=time.time(), returncode=body.returncode)
    store.save_job(job)
    jobs.after_worker(job)
    return {"status": status}


def expire() -> None:
    """Gọi định kỳ từ vòng chạy việc nền: việc của worker im lặng quá TIMEOUT thì chuyển sang hỏng."""
    for job in store.list_jobs():
        if job["kind"] in KINDS and job["status"] == "running" and job.get("worker"):
            if time.time() - job.get("heartbeat", job["started"]) > TIMEOUT:
                with (jobs.LOGS / f"{job['id']}.log").open("a", encoding="utf-8") as file:
                    file.write(f"\nGPU worker im lặng quá {TIMEOUT // 60} phút, coi như việc hỏng\n")
                store.save_job({**job, "status": "failed", "finished": time.time()})


def stop(job: dict) -> None:
    """Người dùng bấm Dừng: đánh dấu đã dừng, worker biết ở lần gửi log tiếp theo và tự tắt tiến trình train."""
    jobs._stopped.add(job["id"])
    store.save_job({**job, "status": "stopped", "finished": time.time()})

