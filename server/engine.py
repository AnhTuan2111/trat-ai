"""Gọi model: đọc chữ cả trang, tìm chỗ điền số và ngày, tìm con dấu.

Các model nạp một lần rồi giữ trong bộ nhớ. PaddlePaddle và VietOCR không chạy an toàn khi nhiều request cùng gọi,
nên mọi lần chạy đi qua một khoá: request sau đợi request trước xong.
"""
import threading
import time

import cv2
import numpy as np
from PIL import Image

from trat import pdf_text
from trat.ink import drop_ink
from trat.layout_rules import HEADER_RATIO, Piece, find_fields
from trat.recognizer import load_recognizer

TASKS = [
    {"id": "ocr", "name": "Đọc chữ cả trang", "code": "OCR",
     "description": "PaddleOCR tìm từng dòng chữ, VietOCR đọc chữ trong dòng. Trả về chữ, confidence và toạ độ."},
    {"id": "fields", "name": "Tìm chỗ điền số và ngày", "code": "FIELDS",
     "description": "PDF có lớp text thì đọc thẳng, không thì OCR phần đầu trang. Lấy Quốc hiệu làm mốc theo Nghị định 30."},
    {"id": "seal", "name": "Tìm con dấu", "code": "SEAL",
     "description": "Lọc vùng màu đỏ hình tròn, kèm model PP-DocLayout-M. Bản scan đen trắng thì chỉ còn model."},
]


# Khung dòng nghiêng hơn chừng này (dấu đóng chéo) thì xoay thẳng rồi mới đọc. Dòng chữ in lệch vài độ do scan thì để
# nguyên: thử xoay mọi khung trên một trang thì sửa được 5 chữ nhưng làm hỏng 2 chữ, chưa đo trên tập test (issue #14).
TILT_DEGREES = 10

# Phần trên trang giữ nguyên ảnh gốc khi bỏ mực màu trước lúc tìm dòng (issue #27). Bỏ mực cả trang làm số ký hiệu và
# ngày ở phần đầu đọc kém đi; bỏ mực từ 35% trở xuống thì dấu đỏ hết cắt mất chữ đầu của tên người ký. Đo trên 229 bản
# scan của tập test với trat-ocr v4: người ký 155 lên 167, số 216 lên 217, ngày 212 xuống 211
# (`experiments/scores/ocr28_e2e.json`, nhãn v4none và v4below).
INK_KEEP_TOP = 0.35


def _angle(poly) -> float:
    """Góc cạnh trên của khung bốn điểm (trên trái, trên phải, dưới phải, dưới trái) so với phương ngang."""
    dx, dy = poly[1] - poly[0]
    return float(np.degrees(np.arctan2(dy, dx)))


LINE_PAD = 0.06  # nới khung dòng mỗi bên bằng 6% bề dày dòng, xem _pad_poly


def _pad_poly(poly: np.ndarray) -> np.ndarray:
    """Nới khung bốn điểm ra hai phía theo chiều dày của dòng. Model dò dòng trả khung bám sát nét chữ nên dấu thanh
    hay bị cắt mất ("hướng" còn "huớng"), model đọc chữ phải tự đoán lại dấu. Nới theo cạnh ngắn, nên khung nghiêng
    hay chữ dọc cũng nới vuông góc với hướng chạy của dòng chứ không nới dọc theo dòng."""
    pts = np.asarray(poly, dtype=np.float32)
    width = max(np.linalg.norm(pts[0] - pts[1]), np.linalg.norm(pts[2] - pts[3]))
    height = max(np.linalg.norm(pts[0] - pts[3]), np.linalg.norm(pts[1] - pts[2]))
    if height <= width:  # dòng nằm ngang: dày theo cạnh trên trái tới dưới trái
        step = (pts[3] - pts[0]) + (pts[2] - pts[1])
        order = (-1, -1, 1, 1)
    else:  # chữ dọc: dày theo cạnh trên trái tới trên phải
        step = (pts[1] - pts[0]) + (pts[2] - pts[3])
        order = (-1, 1, 1, -1)
    norm = float(np.linalg.norm(step))
    if norm < 1e-6:
        return pts
    shift = step / norm * (min(width, height) * LINE_PAD)
    return pts + np.float32([[s * shift[0], s * shift[1]] for s in order])


def _straighten(pixels: np.ndarray, poly) -> Image.Image:
    """Cắt khung bốn điểm thành ảnh chữ nhật nằm ngang bằng phép biến đổi phối cảnh, như get_rotate_crop_image của
    PaddleOCR. Cắt theo hình chữ nhật bao quanh thì VietOCR nhận chữ nằm chéo, đọc dấu "HỎA TỐC" thành "chây"."""
    pts = _pad_poly(poly)
    width = int(max(np.linalg.norm(pts[0] - pts[1]), np.linalg.norm(pts[2] - pts[3])))
    height = int(max(np.linalg.norm(pts[0] - pts[3]), np.linalg.norm(pts[1] - pts[2])))
    target = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    out = cv2.warpPerspective(pixels, cv2.getPerspectiveTransform(pts, target), (max(width, 1), max(height, 1)),
                              borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_CUBIC)
    if height >= 1.5 * max(width, 1):  # chữ dọc: quay cho nằm ngang
        out = np.rot90(out)
    return Image.fromarray(out)


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self._detector = None
        self._layout = None
        self._recognizers: dict[str | None, object] = {}

    def detector(self):
        if self._detector is None:
            from paddleocr import TextDetection
            self._detector = TextDetection(model_name="PP-OCRv6_small_det", device="cpu")
        return self._detector

    def layout(self):
        if self._layout is None:
            from paddleocr import LayoutDetection
            self._layout = LayoutDetection(model_name="PP-DocLayout-M", device="cpu")
        return self._layout

    def recognizer(self, weights: str | None):
        if weights not in self._recognizers:
            self._recognizers[weights] = load_recognizer("vgg_seq2seq", weights, device="cpu")
        return self._recognizers[weights]

    def read_lines(self, image: Image.Image, weights: str | None, bottom: int | None = None) -> list[dict]:
        """Tìm dòng rồi đọc các dòng. bottom giới hạn vùng đọc từ đầu trang xuống, để đọc ít dòng hơn. Ảnh được bỏ mực
        màu (trat.ink) từ INK_KEEP_TOP trở xuống trước khi tìm dòng."""
        image = drop_ink(image, INK_KEEP_TOP)
        region = image if bottom is None else image.crop((0, 0, image.width, bottom))
        polys = self.detector().predict(np.array(region)[:, :, ::-1].copy())[0]["dt_polys"]
        recognizer = self.recognizer(weights)
        boxes, tilts, crops = [], [], []
        pixels = None
        for poly in polys:
            box = [float(poly[:, 0].min()), float(poly[:, 1].min()), float(poly[:, 0].max()), float(poly[:, 1].max())]
            tilted = abs(_angle(poly)) > TILT_DEGREES
            if tilted:
                pixels = np.array(region) if pixels is None else pixels
                crops.append(_straighten(pixels, poly))
            else:
                # dòng thẳng cũng nới LINE_PAD như dòng nghiêng, để cắt giống ảnh train (scripts/pdf_lines.py)
                pad = (box[3] - box[1]) * LINE_PAD
                crops.append(region.crop((box[0], max(0.0, box[1] - pad), box[2], min(float(region.height), box[3] + pad))))
            boxes.append(box)
            tilts.append(tilted)
        # predict_batch chỉ gom các dòng cùng chiều rộng sau khi co về chiều cao chuẩn, nên chữ ra giống hệt đọc từng dòng
        # (đo 91/91 dòng); đệm trắng cho các dòng khác rộng vào chung lô thì model đọc thêm "- - -" ở phần đệm
        texts, scores = recognizer.predict_batch(crops, return_prob=True) if crops else ([], [])
        lines = []
        for box, tilted, text, score in zip(boxes, tilts, texts, scores):
            line = {"kind": "line", "text": text, "score": round(float(score), 3), "box": [round(v) for v in box]}
            if tilted:
                line["tilted"] = True
            lines.append(line)
        lines.sort(key=lambda line: (line["box"][1], line["box"][0]))
        return lines

    def run(self, task: str, image: Image.Image, pdf_page, weights: str | None) -> dict:
        with self.lock:
            start = time.time()
            if task == "ocr":
                result = {"items": self.read_lines(image, weights)}
                result["summary"] = f"{len(result['items'])} dòng"
            elif task == "fields":
                result = self._fields(image, pdf_page, weights)
            elif task == "seal":
                result = self._seals(image)
            else:
                raise ValueError(f"không có tác vụ {task}")
            result["seconds"] = round(time.time() - start, 2)
            return result

    def _fields(self, image: Image.Image, pdf_page, weights: str | None) -> dict:
        if pdf_page is not None and pdf_text.has_good_text(pdf_page):
            route, pieces, lines = "text", pdf_text.pieces(pdf_page), []
            fields = find_fields(pieces, image.width, image.height)
        else:
            route = "ocr"
            lines = self.read_lines(image, weights, bottom=int(image.height * HEADER_RATIO))
            pieces = [Piece(line["text"], tuple(line["box"]), tilted=line.get("tilted", False)) for line in lines]
            fields = find_fields(pieces, image.width, image.height, image)
        items = list(lines)
        labels = {"number": "Dòng số", "date": "Dòng ngày"}
        for key, field in fields.items():
            if not field:
                continue
            items.append({"kind": key, "text": field["text"], "box": [round(v) for v in field["box"]],
                          "filled": field["filled"], "label": labels[key]})
            items.append({"kind": "point", "label": "Chỗ điền số" if key == "number" else "Chỗ điền ngày",
                          "point": [round(v) for v in field["point"]]})
            if field.get("month_point"):
                items.append({"kind": "point", "label": "Chỗ điền tháng", "point": [round(v) for v in field["month_point"]]})
        found = [labels[k].lower() + (" (đã điền)" if f["filled"] else " (còn trống)") for k, f in fields.items() if f]
        summary = ", ".join(found) if found else "không thấy Quốc hiệu hay dòng số, ngày"
        fields_json = {k: ({**f, "box": [round(v) for v in f["box"]]} if f else None) for k, f in fields.items()}
        return {"items": items, "route": route, "fields": fields_json,
                "summary": ("đọc lớp text: " if route == "text" else "OCR: ") + summary}

    def _seals(self, image: Image.Image) -> dict:
        items = []
        for box in red_circles(image):
            items.append({"kind": "seal", "label": "Lọc màu đỏ", "box": box})
        for found in self.layout().predict(np.array(image)[:, :, ::-1].copy())[0]["boxes"]:
            if found["label"] == "seal" and found["score"] > 0.5:
                items.append({"kind": "seal", "label": "PP-DocLayout-M", "score": round(float(found["score"]), 3),
                              "box": [round(v) for v in found["coordinate"]]})
        return {"items": items, "summary": f"{len(items)} khung con dấu" if items else "không thấy con dấu"}


def red_circles(image: Image.Image) -> list[list[int]]:
    """Con dấu đỏ trên bản scan màu: lọc điểm đỏ theo HSV, nở ra cho liền nét, giữ vùng gần vuông và đủ lớn."""
    hsv = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2HSV)
    mask = (((hsv[..., 0] < 10) | (hsv[..., 0] > 165)) & (hsv[..., 1] > 70) & (hsv[..., 2] > 70)).astype(np.uint8) * 255
    mask = cv2.dilate(mask, np.ones((9, 9), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = []
    for i in range(1, count):
        x, y, w, h, _ = stats[i]
        if w > 60 and h > 60 and 0.6 < w / h < 1.6:
            boxes.append([int(x), int(y), int(x + w), int(y + h)])
    return boxes
