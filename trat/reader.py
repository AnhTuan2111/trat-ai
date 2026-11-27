"""Đọc phần đầu trang văn bản: PDF có lớp text thì đọc thẳng, không thì OCR, rồi vẽ chỗ điền tìm được lên ảnh.

Dùng chung cho scripts.find_fields và scripts.eval_fields.
"""
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from trat import pdf_text
from trat.layout_rules import HEADER_RATIO, Piece


class PageReader:
    """Giữ sẵn hai model để đọc nhiều trang mà không nạp lại."""

    def __init__(self, weights: str | None, config: str = "vgg_seq2seq"):
        from paddleocr import TextDetection

        from trat.recognizer import load_recognizer
        self.detector = TextDetection(model_name="PP-OCRv6_small_det", device="cpu")
        self.recognizer = load_recognizer(config, weights, device="cpu")

    def pieces(self, image: Image.Image) -> list[Piece]:
        """OCR phần đầu trang: chỉ chỗ đó có số và ngày, đọc ít dòng thì nhanh hơn."""
        header = image.crop((0, 0, image.width, int(image.height * HEADER_RATIO)))
        polys = self.detector.predict(np.array(header)[:, :, ::-1].copy())[0]["dt_polys"]
        result = []
        for poly in polys:
            box = (float(poly[:, 0].min()), float(poly[:, 1].min()), float(poly[:, 0].max()), float(poly[:, 1].max()))
            text = self.recognizer.predict(header.crop(box))
            result.append(Piece(text, box))
        return result


def read_first_page(path: Path, reader: PageReader | None, force_ocr: bool) -> tuple[Image.Image, list[Piece], str]:
    if path.suffix.lower() == ".pdf":
        page = pdf_text.open_pdf(path)[0]
        image = pdf_text.render(page)
        if not force_ocr and pdf_text.has_good_text(page):
            return image, pdf_text.pieces(page), "text"
    else:
        image = Image.open(path).convert("RGB")
    return image, reader.pieces(image), "ocr"


def draw(image: Image.Image, fields: dict, out: Path) -> None:
    pen = ImageDraw.Draw(image)
    for field in fields.values():
        if field:
            pen.rectangle(field["box"], outline=(0, 90, 220), width=3)
            for key in ("point", "month_point"):
                if field.get(key):
                    x, y = field[key]
                    pen.ellipse((x - 7, y - 7, x + 7, y + 7), fill=(220, 30, 30))
    out.parent.mkdir(parents=True, exist_ok=True)
    image.save(out)
