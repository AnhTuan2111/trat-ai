"""API của Trát và trang web dựng sẵn trong web/dist.

Chạy từ thư mục gốc của repo:
    python -m uvicorn server.main:app --port 8000
rồi mở http://localhost:8000

Trang web cho người dùng gồm bốn trang: Chạy thử (/api/files, /api/try, /api/fill để ghi số và ngày, issue #52), Model
(/api/models, đã gộp Benchmark, issue #39), API key (/api/keys, /api/calls/recent) và Docs (chữ viết sẵn trong web).
Provider cho hệ thống khác gọi nằm ở /v1 (server/provider.py).
"""
import hashlib
import json
import secrets
import shutil
import signal
import statistics
import threading
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

from trat import fill as filling
from trat import pdf_text

from . import auth, llm, playground, provider, releases, store
from .engine import Engine
from .store import FILES, ROOT

IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MAX_BYTES = 80 * 1024 ** 2
DAY = 86400

app = FastAPI(title="Trát")
app.middleware("http")(auth.guard)
app.include_router(provider.router)
engine = Engine()
provider.engine = engine
engine.lite_weights = provider.lite_weights


class Login(BaseModel):
    username: str
    password: str


@app.get("/api/health")
def health():
    """Kubernetes và Docker hỏi đường này. Trong lúc nạp model thì trả 503, để chưa ai gửi văn bản tới một máy chủ còn nạp dở
    rồi phải chờ cả phút."""
    if not provider.ready():
        raise HTTPException(503, "đang nạp model")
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


def keep_sigterm() -> None:
    """Paddle lúc được import gắn handler của nó vào SIGTERM: Kubernetes báo tắt pod là tiến trình chết ngay, request đang trả lời dở bị
    ngắt. Import sẵn ở đây rồi trả SIGTERM về cho uvicorn, để nó ngừng nhận request mới và chờ các request đang chạy xong."""
    handler = signal.getsignal(signal.SIGTERM)
    try:
        import paddle
        paddle.disable_signal_handler()
    except ImportError:
        return
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, handler)


@app.on_event("startup")
def warm_up():
    keep_sigterm()
    threading.Thread(target=provider.warmup, daemon=True).start()
    llm.keep_primed()


# ---- tệp người dùng tải lên để chạy thử

def original(file: dict) -> Path:
    folder = FILES / file["id"]
    return next(folder.glob("original.*"))


def filled(file: dict) -> Path | None:
    """Bản đã ghi số, ngày ở trang Chạy thử (issue #52); chưa ghi thì None."""
    return next((FILES / file["id"]).glob("filled.*"), None)


def page_image(file: dict, page: int, forms: bool = True, written: bool = False) -> Path:
    """Ảnh của một trang, vẽ ở 150 DPI kèm ô chữ ký của văn bản ký số, như ảnh hệ thống gửi cho trat-ocr. forms=False
    thì bỏ các ô đó, như bản chưa ký hệ thống gửi cho trat-sign-layout (issue #31). written=True thì vẽ từ bản đã ghi số,
    ngày, chưa có bản đó thì vẽ từ tệp gốc."""
    if not 0 <= page < file["pages"]:
        raise HTTPException(404, "không có trang này")
    source = (filled(file) if written else None) or original(file)
    name = f"page-{page}" + ("" if forms or file["kind"] != "pdf" else "-unsigned") + ("-filled" if source != original(file) else "")
    target = FILES / file["id"] / f"{name}.png"
    if not target.exists():
        if file["kind"] == "pdf":
            pdf = pdf_text.open_pdf(source, forms=forms)
            pdf_text.render(pdf[page]).save(target)
            pdf.close()
        else:
            Image.open(source).convert("RGB").save(target)
    return target


def need_file(file_id: str) -> dict:
    file = store.get_file(file_id)
    if not file:
        raise HTTPException(404, "không có tệp này")
    return file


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
def get_page(file_id: str, page: int, forms: int = 1, filled: int = 0):
    return FileResponse(page_image(need_file(file_id), page, bool(forms), bool(filled)), media_type="image/png")


class TryRequest(BaseModel):
    file_id: str
    model: str
    page: int = 0


@app.post("/api/try")
async def try_model(body: TryRequest):
    file = need_file(body.file_id)
    if body.model not in provider.MODELS:
        raise HTTPException(400, f"không có model {body.model}")
    page_image(file, body.page)  # báo 404 sớm khi trang không có
    try:
        result = await run_in_threadpool(playground.run, body.model, file, body.page, original(file),
                                         lambda n, forms=True: page_image(file, n, forms))
    except ValueError as error:
        raise HTTPException(400, str(error))
    result["image"]["url"] = f"/api/files/{file['id']}/pages/{body.page}.png"
    state = result.pop("fill_state", None)
    if state is not None:
        # lần chạy mới thì bắt đầu lại từ tệp gốc: bỏ bản đã ghi số, ngày của lần trước
        clear_filled(file)
        (FILES / file["id"] / "fill.json").write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return result


# ---- ghi số, ngày lên tệp ở trang Chạy thử (issue #52)

class FillBody(BaseModel):
    file_id: str
    issueNumber: str | None = None
    symbol: str | None = None
    place: str | None = None
    day: int | None = None
    month: int | None = None
    year: int | None = None
    docType: str | None = None
    boxes: dict[str, list[float]] = {}
    edit: list[str] = []


def clear_filled(file: dict) -> None:
    folder = FILES / file["id"]
    for path in [*folder.glob("filled.*"), *folder.glob("page-*-filled.png")]:
        path.unlink(missing_ok=True)


def fill_analysis(body: FillBody) -> tuple[dict, dict]:
    """Chạy lại trat.fill trên trạng thái đã lưu lúc chạy trat-sign-layout, với số, ngày, cách ghi và ô người dùng kéo."""
    file = need_file(body.file_id)
    path = FILES / file["id"] / "fill.json"
    if not path.exists():
        raise HTTPException(400, "chạy trat-sign-layout trên tệp này trước")
    state = json.loads(path.read_text(encoding="utf-8"))
    rows = [filling.Row(r["text"], r["box"], [filling.Word(**w) for w in r["words"]], r["font"], r.get("baseline"),
                        r.get("size_pt")) for r in state["rows"]]
    image = Image.open(page_image(file, 0, False)).convert("RGB") if state.get("scan") else None
    found = filling.analyze(state["zones"], rows, 1, body.model_dump(exclude={"file_id"}, exclude_none=True), image)
    found.pop("rows")
    return file, found


@app.post("/api/fill/check")
def fill_check(body: FillBody):
    return fill_analysis(body)[1]


@app.post("/api/fill")
def fill_write(body: FillBody):
    file, found = fill_analysis(body)
    if found["errors"]:
        raise HTTPException(400, found["errors"][0])
    writes = filling.writes_of(found)
    if not writes:
        raise HTTPException(400, "chưa có số hay ngày để ghi")
    clear_filled(file)
    folder = FILES / file["id"]
    signed = False
    try:
        if file["kind"] == "pdf":
            signed = filling.write_pdf(original(file), folder / "filled.pdf", 0, writes)
        else:
            filling.write_image(Image.open(original(file)), writes).save(folder / "filled.png")
    except filling.FillError as error:
        raise HTTPException(400, str(error))
    return {"url": f"/api/files/{file['id']}/pages/0.png?forms=0&filled=1&v={int(time.time() * 1000)}",
            "signed": signed, "fill": found}


@app.delete("/api/fill/{file_id}")
def fill_undo(file_id: str):
    clear_filled(need_file(file_id))
    return {"ok": True}


@app.get("/api/files/{file_id}/filled")
def fill_download(file_id: str):
    file = need_file(file_id)
    path = filled(file)
    if path is None:
        raise HTTPException(404, "chưa ghi số, ngày lên tệp này")
    return FileResponse(path, filename=f"{Path(file['name']).stem}-filled{path.suffix}")


# ---- model: phiên bản đọc từ model/releases.json, số liệu 30 ngày từ bảng api_calls (issue #39)

def _model(name: str, title: str, since: float) -> dict:
    rows = store.calls(name, since)
    ok = [row["ms"] for row in rows if row["status"] == 200]
    return {"id": name, "title": title, "pipeline": provider.PIPELINES[name], **releases.entry(name),
            "mean_ms": statistics.fmean(ok) if ok else None, "calls": len(rows), "errors": len(rows) - len(ok),
            "recent": [[row["ts"], row["ms"], row["status"]] for row in rows[-30:]]}


@app.get("/api/models")
def list_models():
    since = time.time() - 30 * DAY
    return [_model(name, title, since) for name, title in provider.MODELS.items()]


@app.get("/api/models/{model}")
def model_detail(model: str):
    if model not in provider.MODELS:
        raise HTTPException(404, f"không có model {model}")
    since = time.time() - 30 * DAY
    rows = store.calls(model, since)
    return {**_model(model, provider.MODELS[model], since),
            "history": [[row["ts"], row["ms"], row["status"]] for row in rows[-5000:]]}


# ---- API key cho bên gọi /v1

class NewKey(BaseModel):
    name: str


# ngày tính theo giờ Việt Nam (GMT+7) dù máy chủ đặt múi giờ nào
VN = 7 * 3600


def _days(rows: list[dict], days: int = 30) -> tuple[list[int], list[int]]:
    """Số lần gọi và số lần lỗi mỗi ngày trong days ngày gần nhất, ngày cuối là hôm nay."""
    today = int((time.time() + VN) // DAY)
    calls, errors = [0] * days, [0] * days
    for row in rows:
        i = days - 1 - (today - int((row["ts"] + VN) // DAY))
        if 0 <= i < days:
            calls[i] += 1
            errors[i] += row["status"] != 200
    return calls, errors


@app.get("/api/keys")
def list_keys():
    rows = store.key_calls(time.time() - 30 * DAY)
    by_key: dict[str, list[dict]] = {}
    for row in rows:
        by_key.setdefault(row["key_id"], []).append(row)

    def usage(key_id: str) -> dict:
        calls, errors = _days(by_key.get(key_id, []))
        return {"days": calls, "errors_days": errors}
    return {"keys": [{**key, **usage(key["id"])} for key in store.list_keys()],
            "server": {"enabled": bool(auth.env("TRAT_API_TOKEN")), **store.key_usage("env"), **usage("env")}}


@app.get("/api/calls/recent")
def recent_calls():
    return [{"ts": row["ts"], "key": row["name"] or ("Cấu hình máy chủ" if row["key_id"] == "env" else "key đã xoá"),
             "model": row["model"], "ms": row["ms"], "status": row["status"]} for row in store.recent_calls(10)]


@app.post("/api/keys")
def create_key(body: NewKey):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "đặt tên cho key, ví dụ tên hệ thống sẽ gọi")
    raw = "trat_" + secrets.token_hex(16)
    row = store.add_key(store.new_id(), name[:80], f"{raw[:9]}…{raw[-4:]}", hashlib.sha256(raw.encode()).hexdigest())
    return {**row, "key": raw}


@app.delete("/api/keys/{key_id}")
def revoke_key(key_id: str):
    if not store.revoke_key(key_id):
        raise HTTPException(404, "không có key này")
    return {"ok": True}


DIST = ROOT / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        # trang con như /try, /models do React tự dựng, máy chủ luôn trả index.html. index.html gửi kèm no-cache để
        # trình duyệt hỏi lại mỗi lần mở, không giữ bản cũ trỏ tới bản dựng trước sau khi deploy; tệp trong /assets có
        # mã băm trong tên nên vẫn lưu đệm được
        target = DIST / path
        if path and target.is_file():
            return FileResponse(target)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
