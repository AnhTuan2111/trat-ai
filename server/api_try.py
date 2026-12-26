"""API của trang Chạy thử: tệp đã tải lên, đầu vào của các model không đọc tệp, lần chạy thử, ghi số và ngày lên văn bản (issue #52)."""
import json
import shutil
import time
from pathlib import Path

from fastapi import APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import BaseModel

from trat import fill as filling
from trat import pdf_text

from . import playground, provider, store, trials
from .store import DATA, FILES, ROOT

router = APIRouter(prefix="/api")
IMAGE_TYPES = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MAX_BYTES = 80 * 1024 ** 2
SAMPLES = ROOT / "server" / "samples"
MORE_SAMPLES = DATA / "samples"  # người quản trị bỏ thêm văn bản mẫu của cơ quan vào đây


# ---- tệp người dùng tải lên

def original(file: dict) -> Path:
    return next((FILES / file["id"]).glob("original.*"))


def filled(file: dict) -> Path | None:
    """Bản đã ghi số, ngày (issue #52); chưa ghi thì None."""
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
            picture = pdf_text.render(pdf[page])
            pdf.close()
        else:
            picture = Image.open(source).convert("RGB")
        # trang web và luồng chạy thử có thể vẽ cùng một trang một lúc: ghi ra tệp tạm rồi đổi tên, để không ai đọc phải ảnh ghi dở
        draft = target.with_name(f"{target.stem}-{store.new_id()}.tmp")
        picture.save(draft, "PNG")
        draft.replace(target)
    return target


def need_file(file_id: str) -> dict:
    file = store.get_file(file_id)
    if not file:
        raise HTTPException(404, "không có tệp này")
    return file


def save_file(name: str, data: bytes) -> dict:
    suffix = Path(name).suffix.lower()
    if suffix != ".pdf" and suffix not in IMAGE_TYPES:
        raise HTTPException(400, f"{name}: chỉ nhận PDF hoặc ảnh")
    if len(data) > MAX_BYTES:
        raise HTTPException(400, f"{name}: tệp lớn hơn 80 MB")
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
        raise HTTPException(400, f"{name}: không đọc được tệp ({error})")
    return store.add_file(file_id, name, kind, pages, len(data), has_text)


@router.get("/files")
def list_files():
    return store.list_files()


@router.post("/files")
async def upload(files: list[UploadFile]):
    return [save_file(item.filename or "tệp", await item.read()) for item in files]


class Rename(BaseModel):
    name: str


@router.patch("/files/{file_id}")
def rename_file(file_id: str, body: Rename):
    file = need_file(file_id)
    name = " ".join(body.name.split())[:160]
    if not name:
        raise HTTPException(400, "tên tệp không được để trống")
    # đuôi tệp giữ nguyên, để tải về vẫn mở được
    suffix = Path(file["name"]).suffix
    return store.rename_file(file_id, name if name.lower().endswith(suffix.lower()) else name + suffix)


@router.delete("/files/{file_id}")
def delete_file(file_id: str):
    need_file(file_id)
    store.delete_file(file_id)
    shutil.rmtree(FILES / file_id, ignore_errors=True)
    return {"ok": True}


@router.get("/files/{file_id}/original")
def download_file(file_id: str):
    file = need_file(file_id)
    return FileResponse(original(file), filename=file["name"])


@router.get("/files/{file_id}/pages/{page}.png")
def get_page(file_id: str, page: int, forms: int = 1, filled: int = 0):
    return FileResponse(page_image(need_file(file_id), page, bool(forms), bool(filled)), media_type="image/png")


def sample_paths() -> dict[str, Path]:
    found = {}
    for folder in (SAMPLES, MORE_SAMPLES):
        if folder.is_dir():
            found.update({p.name: p for p in sorted(folder.iterdir()) if p.suffix.lower() in {".pdf", *IMAGE_TYPES}})
    return found


@router.get("/samples")
def list_samples():
    """Văn bản mẫu cho người mới mở trang lần đầu. notes.json cạnh tệp mẫu ghi tên và lời giới thiệu từng tệp."""
    notes: dict = {}
    for folder in (SAMPLES, MORE_SAMPLES):
        if (folder / "notes.json").is_file():
            notes.update(json.loads((folder / "notes.json").read_text(encoding="utf-8")))
    return [{"file": name, "title": notes.get(name, [Path(name).stem, ""])[0], "note": notes.get(name, ["", ""])[1]} for name in sample_paths()]


def need_sample(name: str) -> Path:
    path = sample_paths().get(name)
    if path is None:
        raise HTTPException(404, "không có văn bản mẫu này")
    return path


@router.get("/samples/{name}/picture.png")
def sample_picture(name: str):
    path = need_sample(name)
    target = DATA / "cache" / f"sample-{path.stem}.png"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        if path.suffix.lower() == ".pdf":
            pdf = pdf_text.open_pdf(path)
            picture = pdf_text.render(pdf[0])
            pdf.close()
        else:
            picture = Image.open(path).convert("RGB")
        picture.thumbnail((700, 1000))
        picture.save(target)
    return FileResponse(target, media_type="image/png")


@router.post("/samples/{name}")
def use_sample(name: str):
    """Chép văn bản mẫu vào kho tệp; đã chép rồi thì dùng lại tệp ấy."""
    path = need_sample(name)
    have = next((f for f in store.list_files() if f["name"] == path.name and f["size"] == path.stat().st_size), None)
    return have or save_file(path.name, path.read_bytes())


# ---- phần dùng chung của trang Chạy thử: khuôn biểu mẫu, danh mục, tiêu chí, nơi nhận, bảng thời hạn, công cụ. Chưa sửa thì lấy bộ mẫu

SHARED = ("templates", "catalogs", "criteria", "units", "periods", "chat")


def shared(name: str):
    if name not in SHARED:
        raise HTTPException(404, "không có mục này")
    saved = store.get_json(f"try.{name}")
    return saved if saved is not None else json.loads((SAMPLES / f"{name}.json").read_text(encoding="utf-8"))


@router.get("/shared/{name}")
def get_shared(name: str):
    return {"value": shared(name), "changed": store.get_setting(f"try.{name}") is not None}


class Shared(BaseModel):
    value: list | dict | None


@router.put("/shared/{name}")
def put_shared(name: str, body: Shared):
    """value null là quay về bộ mẫu."""
    shared(name)
    if body.value is None:
        store._run("delete from settings where key = ?", (f"try.{name}",))
    else:
        store.set_json(f"try.{name}", body.value)
    return get_shared(name)


@router.get("/examples/{model}")
def examples(model: str):
    return json.loads((SAMPLES / "examples.json").read_text(encoding="utf-8")).get(model, [])


# ---- đầu vào của các model không đọc tệp

DATA_MODELS = [m for m in provider.MODELS if m not in playground.FILE_MODELS]


class NewInput(BaseModel):
    model: str
    name: str
    data: dict


class ChangeInput(BaseModel):
    name: str | None = None
    data: dict | None = None


def need_input(input_id: str) -> dict:
    item = store.get_input(input_id)
    if not item:
        raise HTTPException(404, "không có mục này")
    return item


@router.get("/inputs")
def list_inputs(model: str):
    return store.list_inputs(model)


@router.post("/inputs")
def add_input(body: NewInput):
    if body.model not in DATA_MODELS:
        raise HTTPException(400, f"{body.model} đọc tệp, không có đầu vào riêng")
    return store.add_input(body.model, " ".join(body.name.split())[:160] or "Chưa đặt tên", body.data)


@router.get("/inputs/{input_id}")
def get_input(input_id: str):
    return need_input(input_id)


@router.patch("/inputs/{input_id}")
def change_input(input_id: str, body: ChangeInput):
    need_input(input_id)
    return store.update_input(input_id, " ".join(body.name.split())[:160] or None if body.name is not None else None, body.data)


@router.delete("/inputs/{input_id}")
def delete_input(input_id: str):
    need_input(input_id)
    store.delete_input(input_id)
    return {"ok": True}


# ---- lần chạy thử

class NewTrial(BaseModel):
    model: str
    file_id: str | None = None
    input_id: str | None = None
    page: int = 0
    options: dict = {}


def need_trial(trial_id: str) -> dict:
    trial = trials.get(trial_id)
    if not trial:
        raise HTTPException(404, "không có lần chạy này")
    return trial


@router.post("/trials")
def start_trial(body: NewTrial):
    if body.model not in provider.MODELS:
        raise HTTPException(400, f"không có model {body.model}")
    if body.model in playground.FILE_MODELS:
        file = need_file(body.file_id or "")
        page_image(file, body.page)  # báo 404 sớm khi trang không có
        options = dict(body.options)
        if body.model == "trat-form":
            options["template"] = next((t for t in shared("templates") if t["id"] == options.get("template")), None)
            if options["template"] is None:
                raise HTTPException(400, "chọn khuôn biểu mẫu trước khi chạy")
        if body.model == "trat-sign-layout":
            clear_filled(file)  # lần chạy mới thì bắt đầu lại từ tệp gốc
        return trials.for_file(body.model, file, body.page, original(file), lambda n, forms=True: page_image(file, n, forms), options)
    item = need_input(body.input_id or "")
    if item["model"] != body.model:
        raise HTTPException(400, f"mục này là đầu vào của {item['model']}")
    options, data, draft = dict(body.options), dict(item["data"]), None
    # off, pool: thứ web giữ lại để người dùng tích chọn lại, model không nhận. options.data: sửa tạm cho riêng lần chạy này
    data = {k: v for k, v in data.items() if k not in ("off", "pool")} | (options.pop("data", None) or {})
    if body.model == "trat-classify":
        options["catalogs"] = shared("catalogs")
        if data.get("file_id"):
            file = need_file(data["file_id"])
            draft = (file, original(file), lambda n, forms=True: page_image(file, n, forms))
        if not draft and not (data.get("abstract") or "").strip():
            raise HTTPException(400, "nhập trích yếu hay chọn dự thảo trước khi chạy")
    elif body.model == "trat-search":
        options["criteria"] = [{k: v for k, v in c.items() if k not in ("name", "off")} for c in shared("criteria") if not c.get("off")]
    elif body.model == "trat-retention":
        data["periods"] = shared("periods")
    elif body.model == "trat-route" and not data.get("candidates"):
        data["candidates"] = shared("units")
    return trials.for_input(body.model, data, options, item["id"], draft)


@router.get("/trials")
def list_trials(model: str | None = None, file_id: str | None = None, input_id: str | None = None):
    return store.list_trials(model, file_id, input_id)


@router.get("/trials/last")
def last_trials(model: str):
    return store.last_trials(model)


@router.get("/trials/{trial_id}")
def get_trial(trial_id: str):
    return need_trial(trial_id)


@router.post("/trials/{trial_id}/stop")
def stop_trial(trial_id: str):
    need_trial(trial_id)
    trials.stop(trial_id)
    return {"ok": True}


@router.delete("/trials/{trial_id}")
def delete_trial(trial_id: str):
    if need_trial(trial_id)["status"] == "running":
        raise HTTPException(400, "lần chạy này chưa xong, dừng trước rồi mới xoá")
    store.delete_trial(trial_id)
    return {"ok": True}


class Mark(BaseModel):
    verdict: str | None = None
    value: str | None = None


@router.put("/trials/{trial_id}/marks/{key}")
def mark_trial(trial_id: str, key: str, body: Mark):
    if body.verdict not in (None, "ok", "wrong"):
        raise HTTPException(400, "chấm là ok hay wrong")
    need_trial(trial_id)
    store.set_mark(trial_id, key, body.verdict, body.value)
    return need_trial(trial_id)["marks"]


# ---- ghi số, ngày lên tệp (issue #52)

class FillBody(BaseModel):
    trial_id: str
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
    """Chạy lại trat.fill trên trạng thái lưu cùng lần chạy trat-sign-layout, với số, ngày, cách ghi và ô người dùng kéo."""
    trial = need_trial(body.trial_id)
    state = trials.fill_state(body.trial_id)
    if state is None:
        raise HTTPException(400, "lần chạy này không có chỗ ghi số, ngày; chạy lại và gửi kèm trang 1")
    file = need_file(trial["file_id"])
    rows = [filling.Row(r["text"], r["box"], [filling.Word(**w) for w in r["words"]], r["font"], r.get("baseline"),
                        r.get("size_pt")) for r in state["rows"]]
    image = Image.open(page_image(file, 0, False)).convert("RGB") if state.get("scan") else None
    found = filling.analyze(state["zones"], rows, 1, body.model_dump(exclude={"trial_id"}, exclude_none=True), image)
    found.pop("rows")
    return file, found


@router.post("/fill/check")
def fill_check(body: FillBody):
    return fill_analysis(body)[1]


@router.post("/fill")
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


@router.delete("/fill/{file_id}")
def fill_undo(file_id: str):
    clear_filled(need_file(file_id))
    return {"ok": True}


@router.get("/files/{file_id}/filled")
def fill_download(file_id: str):
    file = need_file(file_id)
    path = filled(file)
    if path is None:
        raise HTTPException(404, "chưa ghi số, ngày lên tệp này")
    return FileResponse(path, filename=f"{Path(file['name']).stem}-filled{path.suffix}")
