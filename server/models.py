"""Danh sách model có trên máy: model đọc chữ (VietOCR, tệp .pth) và các model PaddleOCR đã tải về."""
import json
import os
import re
import time
from pathlib import Path

from .store import ROOT, get_setting

# nơi finetune.py và các lần thử nghiệm ghi model ra
VIETOCR = ROOT / "model" / "vietocr"
SCORES = ROOT / "experiments" / "scores" / "all.txt"
# PaddleX lưu model ở PADDLE_PDX_CACHE_HOME; trat/__init__.py đặt mặc định là model/paddlex trong repo
PADDLE_MODELS = Path(os.environ.get("PADDLE_PDX_CACHE_HOME") or ROOT / "model" / "paddlex") / "official_models"

PADDLE_ROLES = {
    "PP-OCRv6_small_det": "Tìm dòng chữ (detection)",
    "PP-DocLayout-M": "Phân tích bố cục, nhận ra con dấu",
}


def _scores() -> dict[str, dict[str, str]]:
    """Đọc kết quả chấm trong experiments/scores/all.txt: mỗi dòng là <model> <tập test> CER x% (...)."""
    result: dict[str, dict[str, str]] = {}
    if not SCORES.exists():
        return result
    for line in SCORES.read_text(encoding="utf-8").splitlines():
        found = re.match(r"(\S+) (\S+) CER ([\d.]+%)", line)
        if found:
            model, test_set, cer = found.groups()
            key = "base" if model == "base" else Path(model).as_posix()
            result.setdefault(key, {})[test_set] = cer
    return result


def sidecar(path: Path) -> Path:
    """Tệp <model>.pth.json ghi model đã học trên dataset nào; trang Experiment ghi ra sau mỗi lần fine-tune."""
    return path.with_name(path.name + ".json")


def write_trained_on(model_path: Path, train: list[str], val: list[str]) -> None:
    sidecar(model_path).write_text(json.dumps({"train": train, "val": val}, ensure_ascii=False, indent=2), encoding="utf-8")


def trained_on(model_id: str) -> dict | None:
    """Các bộ label model đã thấy lúc train, kèm tên ngắn (như trong bảng điểm) để so với bộ đem chấm.
    None nghĩa là không rõ, vì model train trước khi có tệp ghi này."""
    if model_id == "base":
        return {"train": [], "val": [], "keys": []}
    path = ROOT / model_id
    if not sidecar(path).exists():
        return None
    data = json.loads(sidecar(path).read_text(encoding="utf-8"))
    keys = {_key(set_id) for set_id in data.get("train", []) + data.get("val", [])}
    # real_test_scan là chính các dòng của real_test vẽ lại như bản scan: học real_test thì cũng đã thấy real_test_scan
    keys = sorted(keys | {f"{key}_scan" for key in keys})
    return {"train": data.get("train", []), "val": data.get("val", []), "keys": keys}


def _key(set_id: str) -> str:
    from .labels import key_of  # labels nhập store, nhập ở đây để khỏi vòng tròn khi khởi động
    return key_of(ROOT / set_id)


def recognizers() -> list[dict]:
    scores = _scores()
    default = get_setting("default_model", "base")
    base = VIETOCR / "base" / "vgg_seq2seq.pth"
    items = [{"id": "base", "name": "vgg_seq2seq (gốc)", "path": base.relative_to(ROOT).as_posix(),
              "source": "Bản gốc của VietOCR", "size_mb": _size(base), "updated": _mtime(base),
              "scores": scores.get("base", {})}]
    for path in sorted(VIETOCR.glob("*.pth")):
        relative = path.relative_to(ROOT).as_posix()
        items.append({"id": relative, "name": path.stem, "path": relative, "source": "Fine-tune",
                      "size_mb": _size(path), "updated": _mtime(path), "scores": scores.get(relative, {})})
    for item in items:
        item["default"] = item["id"] == default
        item["trained_on"] = trained_on(item["id"])
    return items


def paddle_models() -> list[dict]:
    items = []
    if PADDLE_MODELS.exists():
        for folder in sorted(PADDLE_MODELS.iterdir()):
            files = [f for f in folder.rglob("*") if f.is_file()]
            items.append({"name": folder.name, "role": PADDLE_ROLES.get(folder.name, "Khác"),
                          "size_mb": round(sum(f.stat().st_size for f in files) / 1024 ** 2, 1),
                          "updated": max((f.stat().st_mtime for f in files), default=time.time())})
    return items


def weights_path(model_id: str) -> str | None:
    """base thì trả None để recognizer dùng weights gốc; còn lại là đường dẫn tệp .pth."""
    if model_id == "base":
        return None
    path = (ROOT / model_id).resolve()
    if ROOT not in path.parents or path.suffix != ".pth" or not path.exists():
        raise ValueError(f"không có model {model_id}")
    return str(path)


def _size(path: Path) -> float:
    return round(path.stat().st_size / 1024 ** 2, 1) if path.exists() else 0.0


def _mtime(path: Path) -> float:
    return path.stat().st_mtime if path.exists() else 0.0
