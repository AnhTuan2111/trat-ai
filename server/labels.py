"""Bộ label: tệp .txt mỗi dòng <ảnh><tab><chữ>, đường dẫn ảnh tính từ một thư mục gốc.

Mỗi script ghi bộ label ở chỗ riêng của nó, nên thư mục gốc suy ra theo chỗ đặt tệp:
    data/*.txt                 make_lines.py, gốc data/
    datasets/*.txt             sinh từ web, gốc datasets/
    datasets/<tên>/*.txt       pdf_lines.py chạy từ web, gốc datasets/<tên>/
    experiments/data/*.txt     pdf_lines.py, gốc experiments/data/
    experiments/lists/*.txt    danh sách gộp cho finetune.py, gốc là thư mục gốc của repo
    out/<trang>/*.txt          read_page.py, gốc out/<trang>/
"""
import fnmatch
import json
import posixpath
import re
from pathlib import Path

from PIL import Image

from . import store
from .store import ROOT

PATTERNS = [
    ("data/*.txt", lambda p: p.parent, "Dữ liệu tự sinh (make_lines.py)"),
    ("datasets/*.txt", lambda p: p.parent, "Dataset tạo trên web"),
    ("datasets/*/*.txt", lambda p: p.parent, "Dòng thật cắt từ PDF (tạo trên web)"),
    ("experiments/data/*.txt", lambda p: p.parent, "Dòng thật cắt từ PDF (pdf_lines.py)"),
    ("experiments/lists/*.txt", lambda p: ROOT, "Danh sách gộp cho fine-tune"),
    ("out/*/*.txt", lambda p: p.parent, "Trang đọc bằng read_page.py"),
]


def _resolve(set_id: str) -> Path:
    path = (ROOT / set_id).resolve()
    if ROOT not in path.parents or path.suffix != ".txt" or not path.exists():
        raise ValueError(f"không có dataset {set_id}")
    return path


def root_of(set_id: str) -> Path:
    path = _resolve(set_id)
    relative = path.relative_to(ROOT).as_posix()
    # so tên theo mẫu thay vì glob cả repo: glob mỗi lần chạy mất cả giây, mà trang Sửa label gọi hàm này cho từng ảnh
    for pattern, root, _ in PATTERNS:
        if fnmatch.fnmatchcase(relative, pattern) and relative.count("/") == pattern.count("/"):
            return root(path)
    return path.parent


def _read(path: Path) -> list[tuple[str, str]]:
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if "\t" in line:
            image, text = line.split("\t", 1)
            rows.append((image, text))
    return rows


def _write(path: Path, rows: list[tuple[str, str]]) -> None:
    temp = path.with_suffix(".tmp")
    temp.write_text("".join(f"{image}\t{text}\n" for image, text in rows), encoding="utf-8")
    temp.replace(path)


# Loại của một bộ label quyết định nó được dùng ở bước nào:
#   train  model học trên đó
#   val    finetune.py thử model trên đó trong lúc train để giữ bản tốt nhất
#   test   khoá lại, chỉ dùng để chấm điểm sau khi train xong
#   draft  label do model tự đọc ra, chưa ai sửa, nên chưa dùng để train hay chấm được
#   other  không đoán được từ tên tệp
ROLES = ("train", "val", "test", "draft", "other")


def guess_role(path: Path) -> str:
    """Đoán loại theo tên tệp mà các script đặt: real_train, mix_val, syn_test, truth, labels..."""
    stem = path.stem
    relative = path.relative_to(ROOT).as_posix()
    if stem == "labels" or re.fullmatch(r"datasets/run_[0-9a-f]+\.txt", relative):
        return "draft"
    if stem == "truth" or stem == "test" or stem.endswith("_test") or stem.endswith("_test_scan"):
        return "test"
    if stem == "val" or stem.endswith("_val"):
        return "val"
    if stem == "train" or stem.endswith("_train"):
        return "train"
    return "other"


def _role_overrides() -> dict[str, str]:
    return json.loads(store.get_setting("set_roles", "{}"))


def role_of(set_id: str) -> str:
    return _role_overrides().get(set_id) or guess_role(_resolve(set_id))


def set_role(set_id: str, role: str) -> None:
    """Người dùng kiểm tra xong một bộ nháp thì đổi nó thành train, val hay test."""
    if role not in ROLES:
        raise ValueError(f"không có loại {role}")
    _resolve(set_id)
    overrides = _role_overrides()
    overrides[set_id] = role
    store.set_setting("set_roles", json.dumps(overrides, ensure_ascii=False))


def _generated_lists() -> set[str]:
    """Danh sách gộp mà trang Experiment tạo ra cho mỗi lần fine-tune (<tên>_train.txt, <tên>_val.txt): chỉ là bản chép
    của các bộ đã chọn, hiện ra thì dễ chọn nhầm, nên ẩn đi."""
    names = {job["params"].get("name", "") for job in store.list_jobs(1000) if job["kind"] == "finetune"}
    return {f"experiments/lists/{name}_{part}.txt" for name in names for part in ("train", "val")}


# experiments/lists đứng trước để khi hai tệp chứa cùng một bộ dòng thì giữ tên mà bảng điểm đang dùng (syn_test
# thay vì data/test); các PATTERNS còn lại giữ thứ tự cũ
SCAN_ORDER = [PATTERNS[4], *PATTERNS[:4], PATTERNS[5]]


def list_sets() -> list[dict]:
    result, seen, signatures = [], set(), set()
    hidden = _generated_lists()
    overrides = _role_overrides()
    for pattern, root, group in SCAN_ORDER:
        for path in sorted(ROOT.glob(pattern)):
            if path in seen:
                continue
            seen.add(path)
            set_id = path.relative_to(ROOT).as_posix()
            if set_id in hidden:
                continue
            rows = _read(path)
            if not rows or not re.search(r"\.(png|jpe?g|webp|bmp|tiff?)$", rows[0][0], re.I):
                continue
            # cùng ảnh, cùng chữ thì là một bộ, chỉ hiện một lần. Ghép đường dẫn bằng chuỗi, không gọi resolve():
            # resolve() trên Windows chậm, 11 nghìn dòng mất 8 giây
            base = root(path)
            prefix = base.relative_to(ROOT).as_posix()
            signature = hash(tuple((posixpath.normpath(f"{prefix}/{image}"), text) for image, text in rows))
            if signature in signatures:
                continue
            signatures.add(signature)
            result.append({"id": set_id, "name": key_of(path), "group": group,
                           "role": overrides.get(set_id) or guess_role(path),
                           "root": base.relative_to(ROOT).as_posix() or ".", "count": len(rows),
                           "updated": path.stat().st_mtime})
    return result


def key_of(path: Path) -> str:
    """Tên ngắn của bộ label trong bảng điểm: truth.txt của out/sample-p1 thành "sample", còn lại là tên tệp."""
    if path.stem in ("truth", "labels"):
        return f"{path.parent.name.removesuffix('-p1')}" + ("" if path.stem == "truth" else "_draft")
    return path.stem


def lines(set_id: str, offset: int, limit: int, query: str = "") -> dict:
    rows = _read(_resolve(set_id))
    indexed = [(i, image, text) for i, (image, text) in enumerate(rows) if query.lower() in text.lower()]
    page = indexed[offset:offset + limit]
    return {"total": len(indexed), "all": len(rows),
            "items": [{"index": i, "image": image, "text": text} for i, image, text in page]}


def image_path(set_id: str, index: int) -> Path:
    rows = _read(_resolve(set_id))
    path = (root_of(set_id) / rows[index][0]).resolve()
    if ROOT not in path.parents:
        raise ValueError("ảnh nằm ngoài thư mục repo")
    return path


def update(set_id: str, index: int, text: str) -> None:
    path = _resolve(set_id)
    rows = _read(path)
    rows[index] = (rows[index][0], text.replace("\t", " ").strip())
    _write(path, rows)


def remove(set_id: str, index: int) -> dict:
    """Bỏ một dòng khỏi bộ, trả lại dòng đã bỏ để web hoàn tác được (ảnh vẫn nằm trên ổ đĩa)."""
    path = _resolve(set_id)
    rows = _read(path)
    image, text = rows.pop(index)
    _write(path, rows)
    return {"index": index, "image": image, "text": text}


def restore(set_id: str, index: int, image: str, text: str) -> None:
    """Chèn lại một dòng vừa xoá vào chỗ cũ (nút Hoàn tác trên web)."""
    path = _resolve(set_id)
    rows = _read(path)
    rows.insert(min(max(index, 0), len(rows)), (image, text.replace("\t", " ").strip()))
    _write(path, rows)


def combine(set_ids: list[str], target: Path) -> int:
    """Gộp nhiều bộ label thành một danh sách có đường dẫn tính từ thư mục gốc của repo, để finetune.py và score.py đọc với --root ."""
    rows = []
    for set_id in set_ids:
        root = root_of(set_id)
        for image, text in _read(_resolve(set_id)):
            rows.append(((root / image).relative_to(ROOT).as_posix(), text))
    target.parent.mkdir(parents=True, exist_ok=True)
    _write(target, rows)
    return len(rows)


def from_run(run: dict, page_image: Path) -> str:
    """Cắt các dòng của một lần chạy OCR thành bộ label nháp trong datasets/run_<id>, để sửa tay trên web."""
    name = f"run_{run['id']}"
    folder = ROOT / "datasets" / name
    folder.mkdir(parents=True, exist_ok=True)
    image = Image.open(page_image).convert("RGB")
    rows = []
    for number, item in enumerate(i for i in run.get("items", []) if i["kind"] == "line"):
        crop = f"{number:03d}.png"
        image.crop(item["box"]).save(folder / crop)
        rows.append((f"{name}/{crop}", item["text"]))
    target = ROOT / "datasets" / f"{name}.txt"
    _write(target, rows)
    return target.relative_to(ROOT).as_posix()
