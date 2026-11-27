"""Đo model PP-DocLayout-M tìm con dấu, đáp án lấy từ chính PDF đã ký số.

    python -m scripts.seal_check pages/public

Khi ký số, phần mềm dán hình con dấu (ảnh PNG màu đỏ) vào PDF thành một đối tượng ảnh, nên đọc được toạ độ
của nó. Trang nào có ảnh đỏ thì đó là đáp án; vẽ trang thành ảnh, cho model tìm "seal", so hai khung.
PDF bản scan không có đáp án: chỉ ghi ảnh có khung model tìm được ra out/seals/ để xem bằng mắt.
"""
import sys
import time
from pathlib import Path

import numpy as np
import pypdfium2.raw as raw
from PIL import ImageDraw

from trat import pdf_text


def iou(a, b) -> float:
    x0, y0, x1, y1 = max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    area = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / area if area else 0.0


def red_images(page, image) -> list[tuple]:
    """Khung (pixel) của các ảnh nhúng trong trang mà phần lớn điểm có mực là màu đỏ: đó là hình con dấu."""
    scale = pdf_text.DPI / 72
    height = page.get_size()[1]
    result = []
    for obj in page.get_objects():
        if obj.type != raw.FPDF_PAGEOBJ_IMAGE:
            continue
        left, bottom, right, top = obj.get_bounds()
        box = (left * scale, (height - top) * scale, right * scale, (height - bottom) * scale)
        if box[2] - box[0] < 40:
            continue
        pixels = np.asarray(image.crop(box)).astype(int)
        inked = pixels.sum(axis=2) < 600
        red = inked & (pixels[..., 0] > pixels[..., 1] + 60) & (pixels[..., 0] > pixels[..., 2] + 60)
        if inked.sum() and red.sum() / inked.sum() > 0.5:
            result.append(box)
    return result


def main() -> None:
    from paddleocr import LayoutDetection
    model = LayoutDetection(model_name="PP-DocLayout-M", device="cpu")
    found = missed = false_alarms = pages_without = 0
    seconds = []
    out = Path("out/seals")
    out.mkdir(parents=True, exist_ok=True)
    for path in sorted(Path(sys.argv[1]).glob("*.pdf")):
        pdf = pdf_text.open_pdf(path)
        scanned = not pdf_text.has_good_text(pdf[0])
        for number in range(min(len(pdf), 30)):
            page = pdf[number]
            image = pdf_text.render(page)
            gold = [] if scanned else red_images(page, image)
            start = time.time()
            boxes = [b["coordinate"] for b in model.predict(np.array(image)[:, :, ::-1].copy())[0]["boxes"]
                     if b["label"] == "seal" and b["score"] > 0.5]
            seconds.append(time.time() - start)
            if scanned:
                if boxes:
                    pen = ImageDraw.Draw(image)
                    for box in boxes:
                        pen.rectangle(box, outline=(0, 90, 220), width=4)
                    image.save(out / f"{path.stem[:24]}-p{number + 1}.png")
                    print(f"{path.name[:32]:<32} trang {number + 1:>2}: scan, model thấy {len(boxes)} dấu, xem {out}")
                continue
            hits = sum(any(iou(g, b) > 0.3 for b in boxes) for g in gold)
            extra = sum(not any(iou(g, b) > 0.3 for g in gold) for b in boxes)
            found, missed, false_alarms = found + hits, missed + len(gold) - hits, false_alarms + extra
            pages_without += not gold
            if gold or boxes:
                print(f"{path.name[:32]:<32} trang {number + 1:>2}: dấu thật {len(gold)}, tìm đúng {hits}, báo nhầm {extra}")
    print(f"\ncon dấu trong PDF ký số: tìm đúng {found}/{found + missed}, báo nhầm {false_alarms} khung "
          f"trên {pages_without} trang không có dấu; mỗi trang {np.median(seconds) * 1000:.0f} ms trên CPU (trung vị)")


if __name__ == "__main__":
    main()
