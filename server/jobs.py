"""Công việc nền: chạy các lệnh trong scripts/ (make_lines, pdf_lines, finetune, score, eval_fields, seal_check)
như gõ lệnh, nhưng do máy chủ gọi và ghi log vào app_data/jobs/<id>.log.

Mỗi lúc chỉ chạy một công việc: fine-tune chiếm gần hết 6 GB của GPU, chấm điểm chiếm CPU, chạy song song thì
cái nào cũng chậm. Công việc sau xếp hàng chờ.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from . import labels, models, store
from .store import DATA, FILES, ROOT

LOGS = DATA / "jobs"
PYTHON = sys.executable

KINDS = {
    "make_lines": "Sinh ảnh dòng chữ",
    "pdf_lines": "Cắt dòng thật từ PDF",
    "finetune": "Fine-tune VietOCR",
    "score": "Chấm điểm model",
    "eval_fields": "Đánh giá tìm chỗ điền",
    "seal_check": "Đánh giá tìm con dấu",
}


def _slug(text: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9_-]+", "_", text).strip("_")
    if not slug:
        raise ValueError("tên chỉ dùng chữ không dấu, số, gạch dưới, gạch nối")
    return slug


def _pdf_folder(source: str, job_id: str) -> str:
    """public là 30 văn bản tải về sẵn; uploads là các PDF đã thả lên trang Tệp, chép ra một thư mục cho script đọc."""
    if source == "public":
        return "pages/public"
    folder = DATA / "pdf_sources" / job_id
    folder.mkdir(parents=True, exist_ok=True)
    for file in store.list_files():
        if file["kind"] == "pdf":
            shutil.copy(next((FILES / file["id"]).glob("original.*")), folder / f"{_slug(Path(file['name']).stem)}.pdf")
    return folder.relative_to(ROOT).as_posix()


def build(kind: str, params: dict, job_id: str) -> tuple[str, list[str]]:
    """Từ tham số trên form ra (tiêu đề, câu lệnh). Câu lệnh giống hệt lệnh gõ trong PowerShell."""
    if kind == "make_lines":
        name = _slug(params["name"])
        return (f"Sinh {params['count']} dòng vào datasets/{name}",
                ["-m", "scripts.make_lines", f"datasets/{name}", str(int(params["count"])), "--seed", str(int(params["seed"]))])
    if kind == "pdf_lines":
        name = _slug(params["name"])
        command = ["-m", "scripts.pdf_lines", _pdf_folder(params["source"], job_id), f"datasets/{name}",
                   "--test", ",".join(params.get("test", [])), "--val", ",".join(params.get("val", []))]
        return f"Cắt dòng thật vào datasets/{name}", command
    if kind == "finetune":
        name = _slug(params["name"])
        if (ROOT / "model" / "vietocr" / f"{name}.pth").exists():
            raise ValueError(f"đã có model tên {name}, đặt tên khác để khỏi ghi đè")
        _check_roles(params["train"], "train", "Ô Train")
        _check_roles(params["val"], "val", "Ô Val")
        if set(params["train"]) & set(params["val"]):
            raise ValueError("một dataset không được vừa làm train vừa làm val")
        train = ROOT / "experiments" / "lists" / f"{name}_train.txt"
        val = ROOT / "experiments" / "lists" / f"{name}_val.txt"
        if not labels.combine(params["train"], train):
            raise ValueError("dataset chọn ở ô Train đang trống")
        if not labels.combine(params["val"], val):
            raise ValueError("dataset chọn ở ô Val đang trống")
        return (f"Fine-tune {name}, {params['iters']} iter",
                ["-m", "scripts.finetune", "--root", ".", "--train", train.relative_to(ROOT).as_posix(),
                 "--val", val.relative_to(ROOT).as_posix(), "--iters", str(int(params["iters"])),
                 "--lr", str(float(params["lr"])), "--batch-size", str(int(params["batch_size"])),
                 "--name", name, "--export", f"model/vietocr/{name}.pth"])
    if kind == "score":
        weights = models.weights_path(params["model"])
        role = labels.role_of(params["set"])
        if role == "draft":
            raise ValueError("dataset này là label nháp do model tự đọc, chưa ai sửa, nên chấm trên nó không đo "
                             "được gì; sửa xong thì gán split Test ở trang Gắn label rồi mới chấm")
        if role in ("train", "val"):
            raise ValueError(f"dataset này là tập {role}; chỉ chấm trên tập test")
        seen = models.trained_on(params["model"])
        if seen and labels.key_of(ROOT / params["set"]) in seen["keys"]:
            raise ValueError("model này đã học dataset này lúc train, nên điểm chấm trên nó không dùng được")
        command = ["-m", "scripts.score", params["set"], "--root", labels.root_of(params["set"]).relative_to(ROOT).as_posix() or "."]
        if weights:
            command += ["--weights", params["model"]]
        model_name = "base" if params["model"] == "base" else Path(params["model"]).stem
        return f"Chấm {model_name} trên {labels.key_of(ROOT / params['set'])}", command
    if kind == "eval_fields":
        command = ["-m", "scripts.eval_fields", _pdf_folder(params["source"], job_id)]
        if models.weights_path(params["model"]):
            command += ["--weights", params["model"]]
        return f"Đánh giá tìm chỗ điền, model {params['model']}", command
    if kind == "seal_check":
        return "Đánh giá tìm con dấu", ["-m", "scripts.seal_check", _pdf_folder(params["source"], job_id)]
    raise ValueError(f"không có loại công việc {kind}")


ROLE_NAMES = {"train": "tập train", "val": "tập val", "test": "tập test", "draft": "label nháp", "other": "chưa rõ loại"}


def _check_roles(set_ids: list[str], wanted: str, field: str) -> None:
    """Ô Train chỉ nhận tập train, ô Val chỉ nhận tập val. Lần 27/11 chọn nhầm real_test làm train, nên chặn ở đây."""
    for set_id in set_ids:
        role = labels.role_of(set_id)
        if role != wanted:
            raise ValueError(f"{field} chỉ nhận {ROLE_NAMES[wanted]}, còn {set_id} là {ROLE_NAMES[role]}")


def test_sets() -> list[str]:
    return [item["id"] for item in labels.list_sets() if item["role"] == "test"]


def create(kind: str, params: dict) -> dict:
    job_id = store.new_id()
    title, command = build(kind, params, job_id)
    job = {"id": job_id, "kind": kind, "title": title, "params": params, "command": command, "status": "queued",
           "created": time.time(), "started": None, "finished": None, "returncode": None}
    store.save_job(job)
    _wake.set()
    return job


_wake = threading.Event()
_running: dict[str, subprocess.Popen] = {}
_stopped: set[str] = set()


def stop(job_id: str) -> None:
    job = store.get_job(job_id)
    if not job:
        raise ValueError("không có công việc này")
    if job["status"] == "queued":
        store.save_job({**job, "status": "stopped", "finished": time.time()})
        return
    from . import worker
    if job["status"] == "running" and job.get("worker"):
        worker.stop(job)
        return
    process = _running.get(job_id)
    if process:
        _stopped.add(job_id)
        # taskkill /T dừng cả các tiến trình con mà script sinh ra
        subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)


def _after(job: dict, log: Path) -> None:
    """Việc làm thêm sau khi script chạy xong."""
    if job["kind"] == "finetune":
        name = _slug(job["params"]["name"])
        for folder in (f"train_{name}", f"valid_{name}"):
            shutil.rmtree(ROOT / folder, ignore_errors=True)
        model = ROOT / "model" / "vietocr" / f"{name}.pth"
        if job["status"] == "done" and model.exists():
            # ghi lại model đã học bộ nào, để trang Chấm điểm chặn việc chấm trên chính bộ đó
            models.write_trained_on(model, job["params"]["train"], job["params"]["val"])
            if job["params"].get("score_after", True):
                model_id = model.relative_to(ROOT).as_posix()
                for set_id in test_sets():
                    try:
                        create("score", {"model": model_id, "set": set_id})
                    except ValueError:
                        pass  # bộ test mà model đã học thì bỏ qua
    if job["kind"] == "score" and job["status"] == "done":
        # ghi điểm vào experiments/scores/all.txt để trang Mô hình hiện ra
        cer = [line for line in read_log(job["id"]).splitlines() if line.startswith("CER ")]
        if cer:
            key = labels.key_of(ROOT / job["params"]["set"])
            scores = ROOT / "experiments" / "scores" / "all.txt"
            scores.parent.mkdir(parents=True, exist_ok=True)
            with scores.open("a", encoding="utf-8") as file:
                file.write(f"{job['params']['model']} {key} {cer[-1]}\n")


def after_worker(job: dict) -> None:
    """GPU worker gửi kết quả xong (server/worker.py): làm các việc thêm như khi chạy ở máy này."""
    _after(job, LOGS / f"{job['id']}.log")


def _loop() -> None:
    from . import worker
    LOGS.mkdir(parents=True, exist_ok=True)
    while True:
        if worker.enabled():
            worker.expire()
        # có GPU worker thì việc fine-tune để worker nhận, máy chủ chỉ chạy các việc còn lại
        queued = [job for job in store.list_jobs() if job["status"] == "queued"
                  and not (job["kind"] == "finetune" and worker.enabled())]
        if not queued:
            _wake.wait(5)
            _wake.clear()
            continue
        job = min(queued, key=lambda j: j["created"])
        log = LOGS / f"{job['id']}.log"
        job.update(status="running", started=time.time())
        store.save_job(job)
        with log.open("w", encoding="utf-8") as output:
            output.write("$ python " + " ".join(job["command"]) + "\n\n")
            output.flush()
            env = {**os.environ, "PYTHONUTF8": "1", "PYTHONUNBUFFERED": "1"}
            try:
                process = subprocess.Popen([PYTHON, *job["command"]], cwd=ROOT, stdout=output,
                                           stderr=subprocess.STDOUT, env=env)
                _running[job["id"]] = process
                code = process.wait()
            except OSError as error:
                output.write(f"không chạy được lệnh: {error}\n")
                code = -1
            _running.pop(job["id"], None)
        status = "stopped" if job["id"] in _stopped else "done" if code == 0 else "failed"
        job.update(status=status, finished=time.time(), returncode=code)
        store.save_job(job)
        try:
            _after(job, log)
        except Exception as error:  # việc phụ hỏng thì ghi vào log, không làm chết vòng chạy
            with log.open("a", encoding="utf-8") as output:
                output.write(f"\n[lỗi sau khi chạy] {error}\n")


def start() -> None:
    # máy chủ tắt giữa chừng thì công việc đang chạy dở coi như hỏng
    for job in store.list_jobs():
        if job["status"] == "running":
            store.save_job({**job, "status": "failed", "finished": time.time()})
    threading.Thread(target=_loop, daemon=True).start()


def read_log(job_id: str, tail: int = 0) -> str:
    """Thanh tiến trình in đè bằng ký tự \\r; chỉ giữ phần cuối của mỗi dòng như cửa sổ lệnh hiện."""
    path = LOGS / f"{job_id}.log"
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    rows = [line.split("\r")[-1] for line in text.split("\n")]
    rows = [row for row in rows if "ReduceMeanCheckIfOneDNNSupport" not in row]
    return "\n".join(rows[-tail:] if tail else rows)


def metrics(job_id: str) -> dict:
    """Điểm loss và độ chính xác trong log fine-tune, để vẽ biểu đồ."""
    train, valid = [], []
    for line in read_log(job_id).splitlines():
        if m := re.search(r"iter: (\d+) - train loss: ([\d.]+)", line):
            train.append([int(m[1]), float(m[2])])
        if m := re.search(r"iter: (\d+) - valid loss: ([\d.]+) - acc full seq: ([\d.]+) - acc per char: ([\d.]+)", line):
            valid.append([int(m[1]), float(m[2]), float(m[3]), float(m[4])])
    return {"train": train, "valid": valid}


def describe(job: dict) -> dict:
    return {**job, "kind_name": KINDS.get(job["kind"], job["kind"]), "params": job["params"]}


def to_json(job: dict) -> str:
    return json.dumps(job, ensure_ascii=False)
