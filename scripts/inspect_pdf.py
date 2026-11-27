"""Xem nhanh mỗi tệp PDF: số trang, trang đầu có lớp text không, có bao nhiêu ảnh.

    python -m scripts.inspect_pdf pages/public
"""
import sys
from pathlib import Path

import pypdfium2
import pypdfium2.raw as raw


def main() -> None:
    for path in sorted(Path(sys.argv[1]).glob("*.pdf")):
        pdf = pypdfium2.PdfDocument(str(path))
        page = pdf[0]
        text = page.get_textpage().get_text_range()
        images = sum(1 for obj in page.get_objects() if obj.type == raw.FPDF_PAGEOBJ_IMAGE)
        first_line = " ".join(text.split())[:70]
        print(f"{path.name[:40]:<40} {len(pdf):>3} trang, trang 1: {len(text):>5} ký tự, {images} ảnh | {first_line}")


if __name__ == "__main__":
    main()
