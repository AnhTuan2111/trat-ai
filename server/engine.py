"""Gọi model: đọc chữ cả trang, tìm chỗ điền số và ngày, tìm con dấu.

Các model nạp một lần rồi giữ trong bộ nhớ. Engine.lock cho tối đa hai trang chạy cùng lúc, request sau đợi có chỗ; các model của
PaddleOCR không chạy được từ nhiều luồng nên đi qua khoá riêng, Engine.paddle.
"""
import importlib.util
import os
import re
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from trat import pdf_text
from trat.ink import drop_ink
from trat.layout_rules import HEADER_RATIO, Piece, find_fields
from trat.recognizer import load_recognizer
from trat.threads import Pool, cpu_threads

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


ORIENT_LINES = 20  # số dòng dài nhất đem đọc ở hai chiều để chọn trang xuôi hay lộn ngược, xem Engine._upright
# Model đoán chiều dòng cho trung bình xác suất lộn ngược cách 0,5 từ chừng này trở lên thì tin luôn, gần 0,5 hơn thì
# mới để VietOCR đọc thử hai chiều. Đo ngày 19/12/2026 trên 215 trang (golden OCR và ảnh xấu đã gắn nhãn), mỗi trang
# thử cả chiều xuôi lẫn quay 180 độ: mọi trang model đoán sai đều có độ cách dưới 0,3; 14 trên 430 lượt rơi vào vùng
# phân vân phải đọc lại.
ORIENT_SURE = 0.3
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


# Model đọc chữ gặp dòng mờ, dài hay khung cắt dính hai dòng thì hay lặp một từ tới hết chuỗi ("thị thị thị ...").
# Bench golden ảnh xấu ngày 18/12/2026 với trat-ocr v7, chưa tiền xử lý: 71 trên 7.180 dòng đọc ra có một từ hay
# cặp từ lặp liền từ bốn lần trở lên. Tiếng Việt có từ láy lặp hai lần ("từ từ") nhưng không lặp tới bốn lần.
# Chuỗi chấm điền ("... ... ... ...") không có chữ cái hay chữ số nên để nguyên.
REPEAT = re.compile(r"(?<!\S)((?=\S*\w)\S+(?: \S+)?)(?: \1(?!\S)){3,}")


def collapse_repeats(text: str) -> str:
    """Giữ một lần cho từ hay cặp từ lặp liền từ bốn lần trở lên."""
    return REPEAT.sub(r"\1", text)


def _looping(text: str) -> bool:
    """Model đọc chữ đã sa vào vòng lặp: một từ lặp liền bốn lần, hay một dấu (trừ dấu chấm) lặp bốn lần."""
    return REPEAT.search(text) is not None or re.search(r"([^\w\s.])\1{3,}", text) is not None


def onnx_options(name: str) -> dict:
    """Tham số để PaddleOCR chạy model bằng ONNX Runtime thay cho Paddle, {} khi chưa có tệp ONNX hay thư viện.

    Máy ảo của cụm không có AVX2, Paddle khi ấy chạy đường rất chậm: model tìm dòng mất 1,96 giây, ONNX Runtime 0,13 giây trên cùng 12
    nhân (24/12/2026), khung dòng giống hệt trên 16 trang thử. Tệp ONNX là bản PaddleOCR phát hành, nằm cạnh bản Paddle trong
    model/paddlex/official_models/<tên>_onnx; máy có mạng thì gọi một lần với engine="onnxruntime" là tự tải về."""
    folder = Path(os.environ["PADDLE_PDX_CACHE_HOME"]) / "official_models" / f"{name}_onnx"
    if os.environ.get("TRAT_ONNX", "1") == "0" or not (folder / "inference.onnx").exists() or importlib.util.find_spec("onnxruntime") is None:
        return {}
    return {"engine": "onnxruntime", "model_dir": str(folder), "engine_config": {"intra_op_num_threads": cpu_threads()}}


class Engine:
    def __init__(self):
        # Hai trang cùng lúc: trang sau được nắn, tìm dòng trong lúc trang trước đọc chữ, vì không bước nào dùng hết các nhân. Máy ít nhân
        # thì từng trang một. PaddlePaddle không chạy được từ nhiều luồng, nên mọi chỗ gọi nó đi qua khoá paddle.
        self.lock = threading.BoundedSemaphore(int(os.environ.get("TRAT_PAGES", "0")) or (2 if cpu_threads() >= 8 else 1))
        self.paddle = threading.RLock()
        self._detector = None
        self._layout = None
        self._line_ori = None
        self._recognizers: dict[str | None, object] = {}
        self._pools: dict[tuple[int, int], Pool] = {}
        self._lite: tuple[str, object] | None = None
        self.timings: dict = {}
        # nơi hỏi đường dẫn model đọc lượt đầu (trat/litereader.py) của bản đang chạy; server/provider.py đặt lại
        self.lite_weights = lambda: None

    def lite(self):
        """Model đọc lượt đầu; None khi bản đang chạy không kèm model ấy, hay TRAT_LITE=0 để bench so với cách chỉ dùng VietOCR."""
        path = self.lite_weights() if os.environ.get("TRAT_LITE", "1") != "0" else None
        if not path:
            return None
        if self._lite is None or self._lite[0] != str(path):
            from trat.litereader import LiteReader
            self._lite = (str(path), LiteReader(path))
        return self._lite[1]

    def _pool(self, jobs: int, most: int = 12) -> Pool:
        """Nhóm luồng cho chừng ấy dòng: nhiều dòng thì mỗi dòng một nhân, còn vài dòng thì mỗi dòng tới bốn nhân, vì lúc đó cả trang chỉ
        chờ dòng lâu nhất."""
        threads = max(1, min(4, cpu_threads() // max(1, jobs)))
        key = (max(1, min(most, cpu_threads() // threads)), threads)
        if key not in self._pools:
            self._pools[key] = Pool(*key)
        return self._pools[key]

    def read_fast(self, recognizer, crops: list[Image.Image]) -> tuple[list[str], list[float]]:
        """Model nhỏ đọc mọi dòng, dòng nào nó chắc dưới ngưỡng thì VietOCR đọc lại. Không có model nhỏ thì VietOCR đọc cả."""
        lite = self.lite()
        if lite is None or not crops:
            self.timings["reread"] = len(crops)
            return self.read(recognizer, crops)
        found = self._pool(len(crops)).map(lite.read, crops)
        texts, scores = [t for t, _ in found], [s for _, s in found]
        doubt = [i for i, (text, score) in enumerate(found) if score < lite.sure or not text]
        self.timings["reread"] = len(doubt)
        for i, text, score in zip(doubt, *self.read(recognizer, [crops[i] for i in doubt])):
            texts[i], scores[i] = text, score
        return texts, scores

    def read(self, recognizer, crops: list[Image.Image]) -> tuple[list[str], list[float]]:
        """Đọc các ảnh dòng, trả chữ và độ tin cậy theo thứ tự đưa vào.

        Mỗi nhân đọc trọn một dòng, tối đa 12 dòng cùng lúc (trat/threads.py); trang nhiều dòng thì 12 không nhanh hơn 8, nhưng trang còn 9 tới
        12 dòng phải đọc lại thì xong trong một đợt thay vì hai. TRAT_READ_WORKERS=1 quay về cách đọc lần lượt để bench so sánh."""
        workers = int(os.environ.get("TRAT_READ_WORKERS", "0")) or min(12, cpu_threads())
        if not crops:
            return [], []
        if workers == 1 or len(crops) == 1:
            texts, scores = recognizer.predict_batch(crops, return_prob=True)
            return list(texts), list(scores)
        # dòng dài đọc trước, để cuối trang không còn một nhân kéo nốt dòng dài trong lúc các nhân khác ngồi chờ
        order = sorted(range(len(crops)), key=lambda i: -crops[i].width / max(1, crops[i].height))
        texts, scores = [""] * len(crops), [0.0] * len(crops)
        found = self._pool(len(crops), workers).map(lambda i: recognizer.predict_batch([crops[i]], return_prob=True), order)
        for i, (text, score) in zip(order, found):
            texts[i], scores[i] = text[0], score[0]
        return texts, scores

    def warm(self, weights: str | None) -> None:
        """Đọc thử một trang tự vẽ lúc máy chủ khởi động. Nạp weights vào RAM chưa đủ: lượt chạy đầu của paddle và torch còn phải
        dựng cách tính cho từng phép, đo ngày 23/12/2026 trên cụm thì trang đầu mất 58 giây, trang sau 14 giây."""
        page = Image.new("RGB", (1240, 1754), "white")  # khổ A4 ở 150 dpi, cỡ trang hệ thống hay gửi
        draw = ImageDraw.Draw(page)
        font = ImageFont.load_default(size=24)
        for i in range(24):  # dòng dài ngắn khác nhau như trang thật
            draw.text((120, 120 + 60 * i), "Cong van so 123/QD-UBND ngay 01 thang 12 nam 2026 "[: 14 + 3 * (i % 13)] * (1 + i % 2),
                      fill="black", font=font)
        with self.lock:
            self.read_lines(page, weights, prepare=True)

    def detector(self):
        if self._detector is None:
            from paddleocr import TextDetection
            # TRAT_DET_DIR: thư mục model dò dòng đã export (inference.json, inference.pdiparams, inference.yml) để
            # bench một bản fine-tune mà không đè bản gốc trong model/paddlex; để trống thì dùng bản gốc PP-OCRv6_small_det
            det_dir = os.environ.get("TRAT_DET_DIR") or None
            options = ({} if det_dir else onnx_options("PP-OCRv6_small_det")) or {"model_dir": det_dir, "cpu_threads": cpu_threads()}
            self._detector = TextDetection(model_name="PP-OCRv6_small_det", device="cpu", **options)
        return self._detector

    def line_orientation(self, crops: list[Image.Image]) -> list[float]:
        """Xác suất mỗi dải chữ đang lộn ngược 180 độ, theo model PP-LCNet_x1_0_textline_ori của PaddleOCR (vài phần
        trăm giây cho 20 dòng, so với hàng chục giây khi bắt VietOCR đọc thử hai chiều)."""
        if not crops:
            return []
        if os.environ.get("TRAT_ORIENT_MODEL", "1") == "0":
            # tắt model để bench so với cách cũ: trả 0,5 cho mọi dòng, nơi gọi coi là phân vân và để VietOCR đọc hai chiều
            return [0.5] * len(crops)
        if self._line_ori is None:
            from paddleocr import TextLineOrientationClassification
            options = onnx_options("PP-LCNet_x1_0_textline_ori") or {"cpu_threads": cpu_threads()}
            self._line_ori = TextLineOrientationClassification(model_name="PP-LCNet_x1_0_textline_ori", device="cpu", **options)
        images = [np.ascontiguousarray(np.array(c.convert("RGB"))[:, :, ::-1]) for c in crops]
        with self.paddle:
            found = list(self._line_ori.predict(images, batch_size=len(crops)))
        return [float(r["scores"][0]) if r["label_names"][0] == "180_degree" else 1 - float(r["scores"][0])
                for r in found]

    def layout(self):
        if self._layout is None:
            from paddleocr import LayoutDetection
            self._layout = LayoutDetection(model_name="PP-DocLayout-M", device="cpu")
        return self._layout

    def recognizer(self, weights: str | None):
        if weights not in self._recognizers:
            self._recognizers[weights] = load_recognizer("vgg_seq2seq", weights, device="cpu")
        return self._recognizers[weights]

    def read_lines(self, image: Image.Image, weights: str | None, bottom: int | None = None,
                   prepare: bool = False) -> list[dict]:
        """Tìm dòng rồi đọc các dòng. bottom giới hạn vùng đọc từ đầu trang xuống, để đọc ít dòng hơn. Ảnh được bỏ mực
        màu (trat.ink) từ INK_KEEP_TOP trở xuống trước khi tìm dòng.

        prepare=True thì trang đi qua trat.preprocess trước: cắt trang khỏi nền ảnh chụp, nắn nghiêng, quay đúng chiều,
        cân sáng, phóng chữ nhỏ. Khung dòng trả về vẫn theo toạ độ ảnh gửi vào. Không dùng cùng bottom, vì phần đầu trang
        chỉ biết được sau khi đã quay đúng chiều."""
        recognizer = self.recognizer(weights)
        # số giây của từng bước ở lần gọi gần nhất, để bench in ra bước nào tốn thời gian
        self.timings = timings = {}
        clock = time.perf_counter()
        prepared = None
        if prepare:
            from trat.preprocess import prepare as prepare_page
            photo = image
            prepared = prepare_page(photo, orient=False)
            timings["prepare"] = time.perf_counter() - clock
            clock = time.perf_counter()
            image, polys = self._find_lines(prepared)
            timings["detect"] = time.perf_counter() - clock
            # Đo phối cảnh cần khung dòng, nên dùng luôn khung vừa tìm. Trang vốn phẳng (bản scan, trang PDF) thì xong ở đây, chỉ
            # tìm dòng một lượt; trước 23/12/2026 trang nào cũng tìm thêm một lượt trên ảnh thu nhỏ, mất khoảng 5 giây trên
            # cụm. Trang chụp xiên thì chuẩn bị lại từ ảnh gửi vào, lần này nắn phối cảnh trước khi cân sáng và phóng chữ.
            # TRAT_PERSPECTIVE=0 tắt bước này để bench so với cách chỉ nắn nghiêng.
            clock = time.perf_counter()
            if (os.environ.get("TRAT_PERSPECTIVE", "1") != "0" and not {"page", "flat"} & set(prepared.steps)
                    and self._slanted(prepared, polys)):
                prepared = prepare_page(photo, orient=False, detect=self._detect)
                image, polys = self._find_lines(prepared)
            timings["perspective"] = time.perf_counter() - clock
            timings["steps"] = list(prepared.steps)
            clock = time.perf_counter()
            if not self._reads_well(image, polys):
                image, polys = self._upright(prepared, recognizer, image, polys)
            timings["upright"] = time.perf_counter() - clock
        else:
            image = drop_ink(image, INK_KEEP_TOP)
        region = image if bottom is None else image.crop((0, 0, image.width, bottom))
        if prepared is None:
            clock = time.perf_counter()
            polys = self._detect(np.array(region))
            timings["detect"] = time.perf_counter() - clock
        boxes, quads, tilts, crops, flips = [], [], [], [], {}
        pixels = None
        for poly in polys:
            box = [float(poly[:, 0].min()), float(poly[:, 1].min()), float(poly[:, 0].max()), float(poly[:, 1].max())]
            corners = np.asarray(poly, dtype=np.float32) if prepared is None else prepared.map_points(poly)
            if prepared is not None:
                original = [float(corners[:, 0].min()), float(corners[:, 1].min()),
                            float(corners[:, 0].max()), float(corners[:, 1].max())]
            tilted = abs(_angle(poly)) > TILT_DEGREES
            if tilted:
                pixels = np.array(region) if pixels is None else pixels
                crop = _straighten(pixels, poly)
                crops.append(crop)
                # Trên một trang có thể có dòng ngang, dòng dọc, dòng chéo, dòng lộn ngược (mây chữ, biển chỉ đường).
                # Khung bốn điểm không cho biết đầu dòng nằm phía nào: model đoán chiều dòng quyết những dòng nó chắc,
                # dòng nó phân vân thì đọc thêm bản quay 180 độ, lấy bản VietOCR tự tin hơn. Dòng ngang thẳng thì
                # chiều trang đã do _upright quyết.
                flips[len(crops) - 1] = crop.rotate(180)
            else:
                # dòng thẳng cũng nới LINE_PAD như dòng nghiêng, để cắt giống ảnh train (scripts/pdf_lines.py)
                pad = (box[3] - box[1]) * LINE_PAD
                crops.append(region.crop((box[0], max(0.0, box[1] - pad), box[2], min(float(region.height), box[3] + pad))))
            boxes.append(box if prepared is None else original)
            quads.append([[round(float(x)), round(float(y))] for x, y in corners])
            tilts.append(tilted)
        if flips:
            for (i, flipped), p180 in zip(list(flips.items()), self.line_orientation([crops[i] for i in flips])):
                if p180 >= 0.5 + ORIENT_SURE:
                    crops[i] = flipped
                if abs(p180 - 0.5) >= ORIENT_SURE:
                    del flips[i]
        straight_sure = float(os.environ.get("TRAT_STRAIGHT_FLIP", "0"))
        if straight_sure > 0:
            # lab: dòng thẳng lộn ngược (báo gập, chồng tờ) chỉ lật khi model đoán chiều dòng rất chắc
            idx = [i for i, t in enumerate(tilts) if not t]
            timings["straight_flipped"] = 0
            straight = self.line_orientation([crops[i] for i in idx])
            for i, p180 in zip(idx, straight):
                if p180 >= straight_sure:
                    # dòng thẳng model nghi lộn ngược: đọc cả hai chiều, lấy bản VietOCR tự tin hơn (như dòng nghiêng phân vân)
                    flips[i] = crops[i].rotate(180)
                    timings["straight_flipped"] += 1
        if os.environ.get("TRAT_VERTICAL", "0") == "1":
            # lab: dòng chữ chạy dọc (gáy sách, cột báo, chữ dọc trên banner) ra khung thẳng mà cao hơn rộng; đọc thêm
            # hai bản quay 90 và 270 độ, bản quay nào tự tin cao và hơn hẳn bản nguyên thì lấy
            tall = [i for i, t in enumerate(tilts) if not t and crops[i].height > 1.5 * crops[i].width
                    and crops[i].height > 60]
            timings["vertical"] = 0
            if tall:
                turned = [(i, d, crops[i].rotate(d, expand=True)) for i in tall for d in (90, 270)]
                vt, vs = recognizer.predict_batch([crops[i] for i in tall] + [c for _, _, c in turned], return_prob=True)
                base = {i: (0.0 if _looping(t) else float(s)) for i, t, s in zip(tall, vt[:len(tall)], vs[:len(tall)])}
                best = {}
                for (i, d, c), t, s in zip(turned, vt[len(tall):], vs[len(tall):]):
                    s = 0.0 if _looping(t) else float(s)
                    if s >= 0.7 and s >= base[i] + 0.2 and s > best.get(i, (0.0, None))[0]:
                        best[i] = (s, c)
                for i, (_, c) in best.items():
                    crops[i] = c
                    flips.pop(i, None)
                timings["vertical"] = len(best)
        # không gom các dòng khác rộng vào chung lô: đệm trắng cho bằng nhau thì model đọc thêm "- - -" ở phần đệm
        clock = time.perf_counter()
        if flips:
            # dòng nghiêng phải đọc hai chiều rồi so độ tự tin, chỉ VietOCR cho độ tự tin so được với nhau
            texts, scores = self.read_fast(recognizer, [c for i, c in enumerate(crops) if i not in flips])
            twice, sure = self.read(recognizer, [crops[i] for i in flips] + list(flips.values()))
            both, first = list(flips), iter(zip(texts, scores))
            merged = [(twice[both.index(i)], sure[both.index(i)]) if i in flips else next(first) for i in range(len(crops))]
            texts = [t for t, _ in merged] + list(twice[len(both):])
            scores = [x for _, x in merged] + list(sure[len(both):])
        else:
            texts, scores = self.read_fast(recognizer, crops)
        timings["read"] = time.perf_counter() - clock
        timings["lines"], timings["flipped"] = len(crops), len(flips)
        texts, scores, flipped_texts, flipped_scores = (list(texts[:len(crops)]), list(scores[:len(crops)]),
                                                        texts[len(crops):], scores[len(crops):])
        for (i, _), text, score in zip(flips.items(), flipped_texts, flipped_scores):
            if (0.0 if _looping(text) else float(score)) > (0.0 if _looping(texts[i]) else float(scores[i])):
                texts[i], scores[i] = text, score
        lines = []
        for i, (box, quad, tilted, text, score) in enumerate(zip(boxes, quads, tilts, texts, scores)):
            # poly: bốn góc khung dòng theo toạ độ ảnh gửi vào, để web tô đúng dòng chéo, dòng dọc; box là hình chữ nhật
            # bao quanh, giữ cho các client cũ
            line = {"kind": "line", "text": collapse_repeats(text), "score": round(float(score), 3),
                    "box": [round(v) for v in box], "poly": quad}
            if prepared is not None:
                # khung trên trang đã nắn phẳng, quay đúng chiều: dùng để xếp dòng thành đoạn theo thứ tự đọc, vì
                # khung theo ảnh gốc của trang chụp nghiêng chồng lên nhau theo phương ngang
                poly = polys[i]
                line["page_box"] = [round(float(poly[:, 0].min())), round(float(poly[:, 1].min())),
                                    round(float(poly[:, 0].max())), round(float(poly[:, 1].max()))]
            if tilted:
                line["tilted"] = True
            lines.append(line)
        if prepared is None:
            lines.sort(key=lambda line: (line["box"][1], line["box"][0]))
        else:
            # xếp theo thứ tự đọc trên trang đã quay đúng chiều, không theo toạ độ ảnh gốc đang nằm nghiêng
            order = sorted(range(len(lines)), key=lambda i: (polys[i][:, 1].min(), polys[i][:, 0].min()))
            lines = [lines[i] for i in order]
        return lines

    def _find_lines(self, prepared):
        """Bỏ mực màu trên trang đã nắn rồi tìm dòng; trả ảnh đã bỏ mực cùng các khung dòng."""
        image = drop_ink(prepared.image, INK_KEEP_TOP)
        return image, self._detect(np.array(image))

    def _detect(self, rgb: np.ndarray):
        pixels = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        with self.paddle:
            return self.detector().predict(pixels)[0]["dt_polys"]

    def _slanted(self, prepared, polys) -> bool:
        """Trang có phải ảnh chụp xiên cần nắn phối cảnh không, đo từ các khung dòng đã tìm trên chính trang ấy."""
        from trat.preprocess import estimate_perspective
        rgb = np.array(prepared.image)
        known = [np.asarray(p, np.float64) for p in polys]

        def detect(small):
            # lần gọi đầu là chính trang này thu nhỏ: đổi tỉ lệ khung đã có. Trang có chữ nằm dọc thì estimate_perspective
            # quay 90 độ rồi gọi lần nữa, khi ấy phải tìm dòng thật trên ảnh đã quay
            nonlocal known
            if known is None:
                return self._detect(small)
            found, known = [p * (small.shape[1] / rgb.shape[1]) for p in known], None
            return found

        return estimate_perspective(rgb, detect) is not None

    def _reads_well(self, image, polys) -> bool:
        """Trang chắc chắn đang xuôi: model đọc lượt đầu đọc rất chắc ít nhất bốn trong 12 dòng dài nhất, vì dòng lộn ngược thì nó không
        ra được chuỗi chữ nào chắc. Đúng vậy thì khỏi chạy bước đoán chiều trang, bớt khoảng 0,8 giây trên cụm. Đo ngày 24/12/2026
        trên 61 trang golden, mỗi trang thử cả xuôi lẫn lật 180 độ: không nhận nhầm trang ngược nào."""
        lite = self.lite()
        if lite is None or not len(polys):
            return False
        boxes = [(float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())) for p in map(np.asarray, polys)]
        wide = [b for b in boxes if b[2] - b[0] > 2 * (b[3] - b[1])]
        if len(wide) < 0.6 * len(boxes):
            return False  # nhiều khung đứng: trang có thể đang nằm dọc
        wide = sorted(wide, key=lambda b: b[0] - b[2])[:12]
        crops = [image.crop((b[0], max(0.0, b[1] - (b[3] - b[1]) * LINE_PAD), b[2], b[3] + (b[3] - b[1]) * LINE_PAD)) for b in wide]
        return sum(score >= 0.9 for _, score in self._pool(len(crops)).map(lite.read, crops)) >= 4

    def _upright(self, prepared, recognizer, image, polys):
        """Quay trang đã nắn nghiêng về chiều đọc, sửa luôn prepared.image, prepared.to_page, prepared.steps; trả ảnh
        đã bỏ mực màu cùng các khung dòng tìm trên ảnh đó. image, polys là kết quả tìm dòng ở chiều đang nằm.

        Sau khi nắn nghiêng, dòng chữ nằm ngang hoặc nằm dọc (khi phép chiếu chọn nhầm trục, gặp ở trang có cột hay
        bảng), xuôi hoặc lộn ngược. Khung dòng phần lớn cao hơn rộng thì trang đang nằm dọc, quay 90 độ. Xuôi hay
        ngược thì để model đọc chữ chọn: đọc ORIENT_LINES dòng dài nhất ở cả hai chiều, chiều nào model tự tin hơn
        là chiều xuôi. Dòng lộn ngược hay bị đọc thành chuỗi lặp (một hàng dấu nháy kép, "THỊ THỊ THỊ") mà model
        vẫn tự tin cao, nên dòng đọc ra chuỗi lặp tính điểm 0.

        Đo ngày 18/12/2026 trên 99 trang (46 trang golden OCR, 53 trang ảnh xấu đã gắn nhãn), mỗi trang thử cả chiều
        đang nằm lẫn quay 180 độ: cách cũ (10 dòng, không phạt chuỗi lặp) lật sai một trang viết tay đứng thẳng ở cả
        hai lượt; cách này không sai lượt nào, chênh điểm nhỏ nhất giữa hai chiều 0,039 (cách cũ 0,014). Model phân
        loại hướng PP-LCNet_x1_0_doc_ori lật sai 3 trang golden đang đứng thẳng nên không dùng."""
        from trat.preprocess import turn

        def rotate_by(degrees):
            rgb, back = turn(np.array(prepared.image), degrees)
            prepared.image = Image.fromarray(rgb)
            prepared.to_page = prepared.to_page @ back
            prepared.steps.append(f"turn {degrees}")
            return self._find_lines(prepared)

        sizes = [(p[:, 0].max() - p[:, 0].min(), p[:, 1].max() - p[:, 1].min()) for p in polys]
        wide = sum(1 for w, h in sizes if w >= 2 * h)
        tall = sum(1 for w, h in sizes if h >= 2 * w)
        if tall > wide:
            image, polys = rotate_by(90)
        boxes = [(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()) for p in polys]
        boxes = [b for b in boxes if b[2] - b[0] >= 2 * (b[3] - b[1])]
        boxes.sort(key=lambda b: b[0] - b[2])
        crops = [image.crop(tuple(float(v) for v in b)) for b in boxes[:ORIENT_LINES]]
        if crops:
            clock = time.perf_counter()
            flipped_share = float(np.mean(self.line_orientation(crops)))
            getattr(self, "timings", {})["orient_model"] = time.perf_counter() - clock
            if abs(flipped_share - 0.5) >= ORIENT_SURE:
                if flipped_share > 0.5:
                    image, polys = rotate_by(180)
                return image, polys
            clock = time.perf_counter()
            texts, upright = self.read(recognizer, crops)
            texts_flipped, flipped = self.read(recognizer, [c.rotate(180) for c in crops])
            getattr(self, "timings", {})["orient_read"] = time.perf_counter() - clock
            upright = [0.0 if _looping(t) else float(p) for t, p in zip(texts, upright)]
            flipped = [0.0 if _looping(t) else float(p) for t, p in zip(texts_flipped, flipped)]
            if float(np.mean(flipped)) > float(np.mean(upright)):
                image, polys = rotate_by(180)
        return image, polys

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
        with self.paddle:
            boxes = self.layout().predict(np.array(image)[:, :, ::-1].copy())[0]["boxes"]
        for found in boxes:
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
