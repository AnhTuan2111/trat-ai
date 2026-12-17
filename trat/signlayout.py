"""Vùng ký cho trat-sign-layout (issue #31): model tìm vùng ký (trat.signnet) chạy trên ảnh trang, bộ chấm dòng
(trat.initial) chọn dòng mang ký nháy trên các dòng hệ thống gửi kèm. Mọi khung trả về theo phần trăm trang, gốc trên
trái, như trường `scanned` của hệ thống.

Hệ thống gửi dòng chữ theo phần trăm trang, không gửi khổ giấy, nên coi mọi trang là A4 (Nghị định 30/2020/NĐ-CP quy định
khổ A4): trang dọc rộng 210 mm, trang ngang rộng 297 mm; ảnh trang cho biết trang dọc hay ngang. Bộ chấm dòng tính đặc
trưng bằng mm, nên dòng được đổi ra pixel của ảnh pdf_text.DPI trước khi chấm.
"""
import io
import pickle
import threading
from pathlib import Path

import numpy as np
from PIL import Image

from trat import pdf_text
from trat.initial import clean, line_features, place
from trat.signnet import SignNet, load, predict
from trat.signzone import MM

# tên loại khung của trat.signzone ứng với tên loại ô của hệ thống
KINDS = {"sign": "SIGN", "seal": "STAMP", "number": "NUMBER", "date": "DATE", "initial": "INITIAL", "ref": "ATTACH_REF"}
SCANNED_KINDS = ("NUMBER", "DATE", "SIGN", "STAMP")  # loại ô hệ thống nhận trong trường scanned
# chỗ trống trên dòng số, dòng ngày (issue #54): hệ thống không có loại ô này, chỉ trat.fill dùng để ghi số, ngày lên bản
# scan, ảnh; ô mang "slot": true và không gửi cho hệ thống
SLOT_KINDS = {"day": "DAY", "month": "MONTH", "year": "YEAR", "place": "PLACE", "symbol": "SYMBOL"}
A4 = (210.0, 297.0)
HOST_DPI = 100  # hệ thống gửi ảnh trang JPEG 100 dpi


class ZoneModels:
    """Giữ model đã nạp theo đường dẫn; đường dẫn đổi (phát hành bản mới) thì nạp lại."""

    def __init__(self):
        self._lock = threading.Lock()
        self._net: tuple[Path, SignNet] | None = None
        self._scorer: tuple[Path, dict] | None = None

    def net(self, path: Path | None) -> SignNet | None:
        if path is None or not path.exists():
            return None
        with self._lock:
            if self._net is None or self._net[0] != path:
                self._net = (path, load(path).eval())
            return self._net[1]

    def scorer(self, path: Path | None) -> dict | None:
        """Bộ chấm dòng: pickle của scripts.train_initial, gồm model, shape (độ lệch khung so với dòng, pixel) và threshold."""
        if path is None or not path.exists():
            return None
        with self._lock:
            if self._scorer is None or self._scorer[0] != path:
                with open(path, "rb") as f:
                    self._scorer = (path, pickle.load(f))
            return self._scorer[1]


def host_jpeg(image: Image.Image, dpi: float = pdf_text.DPI) -> Image.Image:
    """Ảnh trang vẽ ở dpi thu về HOST_DPI rồi nén JPEG, như ảnh hệ thống gửi kèm request."""
    scale = HOST_DPI / dpi
    small = image.convert("RGB").resize((round(image.width * scale), round(image.height * scale)), Image.BILINEAR)
    buffer = io.BytesIO()
    small.save(buffer, "JPEG", quality=75)
    return Image.open(io.BytesIO(buffer.getvalue())).convert("RGB")


def page_number(page: dict, index: int) -> int:
    """Số trang (từ 1): hệ thống gửi khoá "page"; bản cũ của trang Chạy thử gửi "no"; thiếu cả hai thì theo thứ tự."""
    return int(page.get("page") or page.get("no") or index + 1)


def page_size(image: Image.Image | None) -> tuple[float, float]:
    """Cỡ trang theo pixel ở pdf_text.DPI: A4 dọc, hay A4 ngang khi ảnh rộng hơn cao."""
    width, height = A4 if image is None or image.height >= image.width else A4[::-1]
    return width * MM, height * MM


def to_pixels(lines: list[dict], size: tuple[float, float]) -> list[dict]:
    """Dòng của hệ thống (box theo phần trăm trang) thành dòng có box pixel; dòng thiếu chữ hay thiếu box thì bỏ."""
    width, height = size
    out = []
    for line in lines:
        box = line.get("box") or []
        if len(box) != 4 or not str(line.get("text") or "").strip():
            continue
        out.append({"id": line.get("id"), "text": str(line["text"]),
                    "box": [box[0] * width / 100, box[1] * height / 100, box[2] * width / 100, box[3] * height / 100]})
    return out


def percent(box: list[float], size: tuple[float, float]) -> list[float]:
    width, height = size
    x0, y0, x1, y1 = box
    return [round(max(0.0, x0) * 100 / width, 2), round(max(0.0, y0) * 100 / height, 2),
            round(min(width, x1) * 100 / width, 2), round(min(height, y1) * 100 / height, 2)]


def net_zones(model: SignNet, image: Image.Image, page: int, text: bool) -> list[dict]:
    """Khung model tìm vùng ký đoán trên một ảnh trang, mỗi loại cắt theo ngưỡng chọn trên val ghi trong model (model cũ
    không ghi thì 0,5). Trang có lớp text bỏ khung ký nháy, vì bộ chấm dòng đoán loại đó tốt hơn nhiều (issue #30)."""
    zones = []
    for box in predict(model, image, threshold=None):
        if text and box["label"] == "initial":
            continue
        if box["label"] in SLOT_KINDS:
            zones.append({"page": page, "kind": SLOT_KINDS[box["label"]], "box": percent(box["box"], image.size),
                          "confidence": box["score"], "slot": True})
            continue
        if box["label"] not in KINDS:  # dấu giáp lai, dấu khẩn: hệ thống chưa có loại vùng tương ứng
            continue
        zones.append({"page": page, "kind": KINDS[box["label"]], "box": percent(box["box"], image.size),
                      "confidence": box["score"]})
    return zones


def initial_zone(scorer: dict, pages: list[dict], images: dict[int, Image.Image], page_count: int) -> dict | None:
    """Dòng có điểm ký nháy cao nhất trong mọi trang có lớp text, kèm khung đặt ngay sau dòng đó.

    Luôn trả một dòng (khi có dòng), lấy điểm làm confidence, không cắt theo ngưỡng: hệ thống chỉ đặt ký nháy khi tệp đang
    chờ ký nháy, nên câu hỏi còn lại chỉ là ký vào dòng nào. Trả {"page", "line", "box", "confidence"}."""
    best = None
    for index, page in enumerate(pages):
        if not page.get("hasText", True):
            continue
        number = page_number(page, index)
        size = page_size(images.get(number))
        lines = to_pixels(page.get("lines") or [], size)
        if not lines:
            continue
        features = line_features(lines, *size, number, max(page_count, number), 0, 0)
        scores = scorer["model"].predict_proba(np.array(features))[:, 1]
        i = int(np.argmax(scores))
        if best is None or scores[i] > best[0]:
            line = clean(lines)[i]
            best = (float(scores[i]), number, line, size)
    if best is None:
        return None
    score, number, line, size = best
    return {"page": number, "line": line["id"], "box": percent(place(line, scorer["shape"], size[0]), size),
            "confidence": round(score, 3)}


def zones(models: ZoneModels, net_path: Path | None, scorer_path: Path | None, pages: list[dict],
          images: list[Image.Image], page_count: int) -> tuple[list[dict], str | None]:
    """Mọi vùng của các trang gửi lên và id dòng mang ký nháy. Ảnh thứ i ứng với trang thứ i trong pages. Model chưa phát
    hành thì phần đó trả rỗng."""
    by_page = {page_number(page, index): image for index, (page, image) in enumerate(zip(pages, images))}
    out: list[dict] = []
    net = models.net(net_path)
    if net is not None:
        for index, page in enumerate(pages):
            number = page_number(page, index)
            if number in by_page:
                out += net_zones(net, by_page[number], number, bool(page.get("hasText", True)))
    line = None
    scorer = models.scorer(scorer_path)
    if scorer is not None:
        found = initial_zone(scorer, pages, by_page, page_count)
        if found:
            line = found["line"]
            out.append({"page": found["page"], "kind": "INITIAL", "box": found["box"], "confidence": found["confidence"]})
    out.sort(key=lambda z: (z["page"], z["box"][1], z["box"][0]))
    return out, line
