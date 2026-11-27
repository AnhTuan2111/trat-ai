"""Tìm chỗ điền số văn bản và ngày tháng trên trang đầu của một văn bản.

    python -m scripts.find_fields pages/public/1266_qd-ttg_1-signed.signed.pdf
    python -m scripts.find_fields pages/sample.jpg --weights model/vietocr/mix1500lr3.pth
    python -m scripts.find_fields <tệp.pdf> --force-ocr      bỏ qua lớp text, OCR như bản scan

PDF có lớp text tốt thì đọc thẳng chữ và toạ độ, không OCR. Còn lại thì OCR phần đầu trang.
Ảnh kết quả ghi ở out/fields/<tên>.png: khung xanh là dòng tìm được, chấm đỏ là chỗ điền.
"""
import argparse
import json
import time
from pathlib import Path

from trat.layout_rules import find_fields
from trat.reader import PageReader, draw, read_first_page


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("path", type=Path)
    parser.add_argument("--weights")
    parser.add_argument("--force-ocr", action="store_true")
    args = parser.parse_args()

    reader = PageReader(args.weights) if args.force_ocr or args.path.suffix.lower() != ".pdf" else None
    start = time.time()
    try:
        image, pieces, route = read_first_page(args.path, reader, args.force_ocr)
    except AttributeError:
        # PDF không có lớp text tốt mà chưa nạp model OCR
        reader = PageReader(args.weights)
        image, pieces, route = read_first_page(args.path, reader, args.force_ocr)
    fields = find_fields(pieces, image.width, image.height, image if route == "ocr" else None)
    seconds = time.time() - start
    out = Path("out/fields") / f"{args.path.stem}.png"
    draw(image, fields, out)
    print(json.dumps({"route": route, "seconds": round(seconds, 2), **fields}, ensure_ascii=False, indent=1,
                     default=lambda v: [round(x) for x in v]))
    print(f"xem {out}")


if __name__ == "__main__":
    main()
