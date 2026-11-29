"""Lấy chữ trang đầu và trang cuối của từng PDF trong datasets/docs, để train và đo trích thông tin, phân loại.

    python -m scripts.doc_text datasets/docs --weights model/vietocr/mixgov1500lr3.pth --ocr-copies 120

PDF có lớp text thì đọc thẳng; bản scan thì OCR cả trang (PP-OCRv6 det trên CPU, VietOCR trên GPU nếu có). Trang đầu
có số ký hiệu, ngày, loại văn bản, trích yếu; trang cuối có người ký. --ocr-copies N thêm bản OCR cho N văn bản có
lớp text, để model gặp cả chữ có lỗi OCR như khi đọc bản scan thật.

Văn bản ký số thường để trống số và ngày trong lớp text ("Số: /2025/QĐ-UBND", "ngày tháng 9 năm 2025"): hệ thống
ký số ghi số và ngày vào ô chữ ký (form widget) đặt đè lên chỗ trống, không ghi vào lớp text. Gặp chỗ trống như vậy
thì OCR thêm phần đầu trang (HEADER của chiều cao) và đặt chữ OCR đó lên trước chữ lớp text. Ảnh trang luôn render
kèm form widget (pdf_text.open_pdf(forms=True)), không thì OCR cũng chỉ thấy chỗ trống.

Khối ký không phải lúc nào cũng ở trang cuối (văn bản có phụ lục, văn bản hợp nhất), nên "last" là trang ký do
docmodel.signing_page chọn trên lớp text; bản scan không có lớp text thì vẫn lấy trang cuối. Văn bản hợp nhất cũng để
trống số và ngày ở khối xác thực trên trang ký, nên trang ký có chỗ trống như vậy thì OCR cả trang ký rồi thêm vào cuối
lớp text những dòng OCR có số, ngày (with_filled).

Ghi ra <thư mục>/text/<docid>.json (nguồn "text") và <docid>.ocr.json (nguồn "ocr"), hay vào --out, mỗi tệp gồm chữ
trang đầu và trang ký, mỗi hàng chữ một dòng. Chạy lại thì bỏ qua tệp đã có. --first-from <thư mục chữ cũ> lấy lại
chữ trang đầu từ tệp cùng tên ở thư mục đó, khỏi OCR lại trang đầu.
"""
import argparse
import json
import random
import re
from pathlib import Path

import numpy as np
import torch

from trat import pdf_text
from trat.docmodel import signing_page
from trat.layout_rules import Piece
from trat.textlines import to_lines

HEADER = 0.35
# dòng số chỉ có "/..." mà không có con số trước dấu "/", hay dòng ngày thiếu số ngày
BLANK_NUMBER = re.compile(r"Số\s*:?\s*/", re.IGNORECASE)
BLANK_DATE = re.compile(r"ngày\s+tháng|ngày\s*\.{2,}|tháng\s+năm\s+\d{4}", re.IGNORECASE)
# dòng OCR đã có số hay ngày điền đủ (chữ trong ô chữ ký)
# ("Số: 71/VBHN-NHNN", "Hà Nội, ngày 26 tháng 5 năm 2026"); không lấy "Thông tư số 12/2023" hay ngày hiệu lực ở chú thích
FILLED = re.compile(r"Số\s*:\s*\d|,\s*ngày\s*\d{1,2}\s*tháng\s*\d{1,2}\s*năm\s*\d{4}")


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


def needs_header_ocr(text: str) -> bool:
    head = "\n".join(text.splitlines()[:15])
    return bool(BLANK_NUMBER.search(head) or BLANK_DATE.search(head))


def header_text(page, ocr: FullPageOCR) -> str:
    image = pdf_text.render(page)
    return to_lines(ocr.pieces(image.crop((0, 0, image.width, int(image.height * HEADER)))))


def with_filled(text: str, ocr_text: str) -> str:
    """Giữ lớp text của trang ký, thêm vào cuối những dòng OCR có số hay ngày điền đủ.

    OCR cả trang ký thì đọc sai tên người ký ("Đoền Thái Sơn"), nên chỉ lấy từ OCR những dòng lớp text để trống.
    Thêm vào cuối để chúng nằm trong LAST_TOKENS token cuối mà model đọc.
    """
    filled = [line for line in ocr_text.splitlines() if FILLED.search(line)]
    return "\n".join([text] + filled)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--weights", help="weights VietOCR dùng để OCR bản scan")
    parser.add_argument("--ocr-copies", type=int, default=0)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--out", type=Path, help="thư mục ghi chữ, mặc định <thư mục>/text")
    parser.add_argument("--first-from", type=Path, help="thư mục chữ cũ để lấy lại chữ trang đầu")
    args = parser.parse_args()
    out = args.out or args.folder / "text"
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
        pdf = pdf_text.open_pdf(args.folder / "pdf" / f"{docid}.pdf", forms=True)
        use = ocr if source == "ocr" else None
        old = args.first_from / target.name if args.first_from else None
        if old and old.exists() and not has_text[docid]:  # bản scan: trang ký vẫn là trang cuối, chép lại nguyên tệp
            target.write_text(old.read_text(encoding="utf-8"), encoding="utf-8")
            continue
        if old and old.exists():
            saved = json.loads(old.read_text(encoding="utf-8"))
            first, header = saved["first"], saved.get("header_ocr", False)
        else:
            first = page_text(pdf[0], use)
            header = False
            if source == "text" and needs_header_ocr(first):
                if ocr is None:
                    ocr = FullPageOCR(args.weights)
                first = header_text(pdf[0], ocr) + "\n" + first
                header = True
        sign, sign_ocr = len(pdf) - 1, False
        if has_text[docid] and len(pdf) > 1:
            sign = signing_page([""] + [to_lines(pdf_text.pieces(pdf[i])) for i in range(1, len(pdf))])
        last = page_text(pdf[sign], use) if len(pdf) > 1 else ""
        if source == "text" and last and (BLANK_NUMBER.search(last) or BLANK_DATE.search(last)):
            if ocr is None:
                ocr = FullPageOCR(args.weights)
            last, sign_ocr = with_filled(last, page_text(pdf[sign], ocr)), True
        target.write_text(json.dumps({"docid": docid, "source": source, "pages": len(pdf), "header_ocr": header,
                                      "sign_page": sign, "sign_ocr": sign_ocr, "first": first, "last": last},
                                     ensure_ascii=False), encoding="utf-8")
        print(f"{number}/{len(jobs)} {docid} {source}", flush=True)


if __name__ == "__main__":
    main()
