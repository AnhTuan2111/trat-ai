"""Lấy chữ trang đầu và trang cuối của từng PDF trong datasets/docs, để train và đo trích thông tin, phân loại.

    python -m scripts.doc_text datasets/docs --weights model/vietocr/mixgov1500lr3.pth --ocr-copies 120

PDF có lớp text thì đọc thẳng; bản scan thì OCR cả trang (PP-OCRv6 det trên CPU, VietOCR trên GPU nếu có). Trang đầu
có số ký hiệu, ngày, loại văn bản, trích yếu; trang cuối có người ký. --ocr-copies N thêm bản OCR cho N văn bản có
lớp text, để model gặp cả chữ có lỗi OCR như khi đọc bản scan thật.

Ghi ra <thư mục>/text/<docid>.json (nguồn "text") và <docid>.ocr.json (nguồn "ocr"), mỗi tệp gồm chữ trang đầu và
trang cuối, mỗi hàng chữ một dòng. Chạy lại thì bỏ qua tệp đã có.
"""
import argparse
import json
import random
from pathlib import Path

import numpy as np
import torch

from trat import pdf_text
from trat.layout_rules import Piece


def to_lines(pieces: list[Piece]) -> str:
    """Gom mẩu chữ thành hàng theo toạ độ y, trong hàng xếp theo x; hai cột cùng hàng cách nhau bằng " | "."""
    rows: list[list[Piece]] = []
    for piece in sorted(pieces, key=lambda p: (p.box[1] + p.box[3]) / 2):
        if rows:
            last = rows[-1][-1]
            overlap = min(last.box[3], piece.box[3]) - max(last.box[1], piece.box[1])
            if overlap > 0.5 * min(last.box[3] - last.box[1], piece.box[3] - piece.box[1]):
                rows[-1].append(piece)
                continue
        rows.append([piece])
    lines = []
    for row in rows:
        row.sort(key=lambda p: p.box[0])
        height = max(p.box[3] - p.box[1] for p in row)
        text = row[0].text
        for left, right in zip(row, row[1:]):
            text += (" | " if right.box[0] - left.box[2] > 3 * height else " ") + right.text
        lines.append(text)
    return "\n".join(lines)


class FullPageOCR:
    def __init__(self, weights: str | None):
        from paddleocr import TextDetection

        from trat.recognizer import load_recognizer
        self.detector = TextDetection(model_name="PP-OCRv6_small_det", device="cpu")
        device = "cuda:0" if torch.cuda.is_available() else "cpu"
        self.recognizer = load_recognizer("vgg_seq2seq", weights, device=device)

    def pieces(self, image) -> list[Piece]:
        polys = self.detector.predict(np.array(image)[:, :, ::-1].copy())[0]["dt_polys"]
        result = []
        for poly in polys:
            box = (float(poly[:, 0].min()), float(poly[:, 1].min()), float(poly[:, 0].max()), float(poly[:, 1].max()))
            if box[2] - box[0] > 4 and box[3] - box[1] > 4:
                result.append(Piece(self.recognizer.predict(image.crop(box)), box))
        return result


def page_text(page, ocr: FullPageOCR | None) -> str:
    return to_lines(ocr.pieces(pdf_text.render(page)) if ocr else pdf_text.pieces(page))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--weights", help="weights VietOCR dùng để OCR bản scan")
    parser.add_argument("--ocr-copies", type=int, default=0)
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    out = args.folder / "text"
    out.mkdir(parents=True, exist_ok=True)
    ocr = None
    pdfs = sorted((args.folder / "pdf").glob("*.pdf"))
    has_text = {}
    for path in pdfs:
        try:
            has_text[path.stem] = pdf_text.has_good_text(pdf_text.open_pdf(path)[0])
        except Exception as error:  # PDF hỏng thì bỏ
            print(f"bỏ {path.name}: {error}")
    extra = [d for d in sorted(has_text) if has_text[d]]
    random.Random(args.seed).shuffle(extra)
    jobs = [(d, "text" if has_text[d] else "ocr") for d in sorted(has_text)] + [(d, "ocr") for d in extra[:args.ocr_copies]]
    for number, (docid, source) in enumerate(jobs, 1):
        target = out / (f"{docid}.json" if source == "text" and has_text[docid] else f"{docid}.ocr.json")
        if target.exists():
            continue
        if source == "ocr" and ocr is None:
            ocr = FullPageOCR(args.weights)
        pdf = pdf_text.open_pdf(args.folder / "pdf" / f"{docid}.pdf")
        use = ocr if source == "ocr" else None
        first = page_text(pdf[0], use)
        last = page_text(pdf[len(pdf) - 1], use) if len(pdf) > 1 else ""
        target.write_text(json.dumps({"docid": docid, "source": source, "pages": len(pdf), "first": first,
                                      "last": last}, ensure_ascii=False), encoding="utf-8")
        print(f"{number}/{len(jobs)} {docid} {source}", flush=True)


if __name__ == "__main__":
    main()
