"""API của Trát và trang web dựng sẵn trong web/dist.

Chạy từ thư mục gốc của repo:
    python -m uvicorn server.main:app --port 8000
rồi mở http://localhost:8000
"""
import shutil
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from .store import FILES, ROOT

from trat import pdf_text

from . import auth, jobs, labels, models, provider, store, worker
from .engine import TASKS, Engine

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MAX_BYTES = 80 * 1024 ** 2

app = FastAPI(title="Trát")
app.middleware("http")(auth.guard)
app.include_router(worker.router)
app.include_router(provider.router)
engine = Engine()
provider.engine = engine


class Login(BaseModel):
    username: str
    password: str


@app.get("/api/health")
def health():
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    if not auth.enabled():
        return {"user": None, "required": False}
    user = auth.session_user(request)
    if not user:
        raise HTTPException(401, "chưa đăng nhập")
    return {"user": user, "required": True}


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    if not auth.check_password(body.username, body.password):
        time.sleep(1)  # làm chậm việc đoán mật khẩu
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu.")
    response.set_cookie(auth.COOKIE, auth.make_cookie(body.username), max_age=auth.LIFETIME, httponly=True,
                        samesite="lax", secure=auth.is_https(request))
    return {"user": body.username}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.on_event("startup")
def start_jobs():
    jobs.start()
    threading.Thread(target=provider.warmup, daemon=True).start()


def original(file: dict) -> Path:
    folder = FILES / file["id"]
    return next(folder.glob("original.*"))


def page_image(file: dict, page: int) -> Path:
    """Ảnh của một trang, vẽ ở 150 DPI như lúc chạy model; vẽ lần đầu rồi giữ lại."""
    if not 0 <= page < file["pages"]:
        raise HTTPException(404, "không có trang này")
    target = FILES / file["id"] / f"page-{page}.png"
    if not target.exists():
        if file["kind"] == "pdf":
            pdf_text.render(pdf_text.open_pdf(original(file))[page]).save(target)
        else:
            Image.open(original(file)).convert("RGB").save(target)
    return target


def need_file(file_id: str) -> dict:
    file = store.get_file(file_id)
    if not file:
        raise HTTPException(404, "không có tệp này")
    return file


@app.get("/api/overview")
def overview():
    default = store.get_setting("default_model", "base")
    return {"files": store.count("files"), "runs": store.count("runs"), "models": len(models.recognizers()),
            "default_model": default, "recent_runs": store.list_runs(8)}


@app.get("/api/files")
def list_files():
    return store.list_files()


@app.post("/api/files")
async def upload(files: list[UploadFile]):
    saved = []
    for upload_file in files:
        suffix = Path(upload_file.filename or "").suffix.lower()
        if suffix != ".pdf" and suffix not in IMAGE_TYPES:
            raise HTTPException(400, f"{upload_file.filename}: chỉ nhận PDF hoặc ảnh")
        data = await upload_file.read()
        if len(data) > MAX_BYTES:
            raise HTTPException(400, f"{upload_file.filename}: tệp lớn hơn 80 MB")
        file_id = store.new_id()
        folder = FILES / file_id
        folder.mkdir(parents=True)
        path = folder / f"original{suffix}"
        path.write_bytes(data)
        try:
            if suffix == ".pdf":
                pdf = pdf_text.open_pdf(path)
                pages, has_text, kind = len(pdf), pdf_text.has_good_text(pdf[0]), "pdf"
                pdf.close()
            else:
                Image.open(path).verify()
                pages, has_text, kind = 1, False, "image"
        except Exception as error:
            shutil.rmtree(folder, ignore_errors=True)
            raise HTTPException(400, f"{upload_file.filename}: không đọc được tệp ({error})")
        saved.append(store.add_file(file_id, upload_file.filename, kind, pages, len(data), has_text))
    return saved


@app.delete("/api/files/{file_id}")
def delete_file(file_id: str):
    need_file(file_id)
    store.delete_file(file_id)
    shutil.rmtree(FILES / file_id, ignore_errors=True)
    return {"ok": True}


@app.get("/api/files/{file_id}/pages/{page}.png")
def get_page(file_id: str, page: int):
    return FileResponse(page_image(need_file(file_id), page), media_type="image/png")


@app.get("/api/files/{file_id}/original")
def get_original(file_id: str):
    file = need_file(file_id)
    return FileResponse(original(file), filename=file["name"])


@app.get("/api/tasks")
def list_tasks():
    return TASKS


@app.get("/api/models")
def list_models():
    return {"recognizers": models.recognizers(), "paddle": models.paddle_models()}


class DefaultModel(BaseModel):
    id: str


@app.post("/api/models/default")
def set_default(body: DefaultModel):
    try:
        models.weights_path(body.id)
    except ValueError as error:
        raise HTTPException(404, str(error))
    store.set_setting("default_model", body.id)
    return {"ok": True}


class RunRequest(BaseModel):
    file_id: str
    page: int = 0
    task: str
    model: str | None = None


@app.post("/api/runs")
async def run(body: RunRequest):
    file = need_file(body.file_id)
    model_id = body.model or store.get_setting("default_model", "base")
    try:
        weights = models.weights_path(model_id)
    except ValueError as error:
        raise HTTPException(404, str(error))
    image_path = page_image(file, body.page)

    def work():
        image = Image.open(image_path).convert("RGB")
        pdf_page = pdf_text.open_pdf(original(file))[body.page] if file["kind"] == "pdf" else None
        return engine.run(body.task, image, pdf_page, weights), image.size

    try:
        result, (width, height) = await run_in_threadpool(work)
    except ValueError as error:
        raise HTTPException(400, str(error))
    record = {"id": store.new_id(), "file_id": file["id"], "file_name": file["name"], "page": body.page,
              "task": body.task, "model": model_id, "created": time.time(),
              "image": {"width": width, "height": height, "url": f"/api/files/{file['id']}/pages/{body.page}.png"},
              **result}
    store.add_run(record)
    return record


@app.get("/api/runs")
def list_runs():
    return store.list_runs()


@app.get("/api/runs/{run_id}")
def get_run(run_id: str):
    record = store.get_run(run_id)
    if not record:
        raise HTTPException(404, "không có lần chạy này")
    return record


@app.post("/api/runs/{run_id}/labels")
def run_to_labels(run_id: str):
    """Cắt các dòng của một lần chạy OCR thành bộ label nháp để sửa tay."""
    record = store.get_run(run_id)
    if not record:
        raise HTTPException(404, "không có lần chạy này")
    file = need_file(record["file_id"])
    return {"id": labels.from_run(record, page_image(file, record["page"]))}


@app.get("/api/labels")
def list_label_sets():
    return labels.list_sets()


def _label_call(function, *args):
    try:
        return function(*args)
    except (ValueError, IndexError) as error:
        raise HTTPException(404, str(error))


@app.get("/api/labels/lines")
def label_lines(set: str, offset: int = 0, limit: int = 50, q: str = ""):
    return _label_call(labels.lines, set, offset, limit, q)


@app.get("/api/labels/image")
def label_image(set: str, index: int):
    return FileResponse(_label_call(labels.image_path, set, index))


class LabelEdit(BaseModel):
    set: str
    index: int
    text: str


@app.put("/api/labels/line")
def edit_label(body: LabelEdit):
    _label_call(labels.update, body.set, body.index, body.text)
    return {"ok": True}


@app.delete("/api/labels/line")
def delete_label(set: str, index: int):
    return _label_call(labels.remove, set, index)


class LabelRestore(BaseModel):
    set: str
    index: int
    image: str
    text: str


@app.post("/api/labels/line")
def restore_label(body: LabelRestore):
    _label_call(labels.restore, body.set, body.index, body.image, body.text)
    return {"ok": True}


class LabelRole(BaseModel):
    set: str
    role: str


@app.put("/api/labels/role")
def set_label_role(body: LabelRole):
    _label_call(labels.set_role, body.set, body.role)
    return {"ok": True}


@app.get("/api/pdf-docs")
def pdf_docs(source: str = "public"):
    """Các PDF có lớp text mà pdf_lines.py sẽ cắt, để chọn văn bản nào làm test, val."""
    if source == "public":
        paths = sorted((ROOT / "pages" / "public").glob("*.pdf"))
        names = [(path.stem, path) for path in paths]
    else:
        names = [(jobs._slug(Path(file["name"]).stem), original(file)) for file in store.list_files() if file["kind"] == "pdf"]
    result = []
    for name, path in names:
        pdf = pdf_text.open_pdf(path)
        if pdf_text.has_good_text(pdf[0]):
            result.append({"name": name, "pages": len(pdf)})
        pdf.close()
    return result


@app.get("/api/job-kinds")
def job_kinds():
    return jobs.KINDS


@app.get("/api/jobs")
def list_jobs():
    return store.list_jobs()


class JobRequest(BaseModel):
    kind: str
    params: dict


@app.post("/api/jobs")
def create_job(body: JobRequest):
    try:
        return jobs.create(body.kind, body.params)
    except ValueError as error:
        raise HTTPException(400, str(error))
    except KeyError as error:
        raise HTTPException(400, f"thiếu ô {error}")


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str):
    job = store.get_job(job_id)
    if not job:
        raise HTTPException(404, "không có công việc này")
    return job


@app.get("/api/jobs/{job_id}/log")
def job_log(job_id: str, tail: int = 400):
    return {"text": jobs.read_log(job_id, tail)}


@app.get("/api/jobs/{job_id}/metrics")
def job_metrics(job_id: str):
    return jobs.metrics(job_id)


@app.post("/api/jobs/{job_id}/stop")
def stop_job(job_id: str):
    try:
        jobs.stop(job_id)
    except ValueError as error:
        raise HTTPException(404, str(error))
    return {"ok": True}


DIST = ROOT / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        # trang con như /files, /playground do React tự dựng, máy chủ luôn trả index.html
        target = DIST / path
        return FileResponse(target if path and target.is_file() else DIST / "index.html")
