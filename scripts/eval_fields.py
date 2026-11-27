"""Đo đường OCR bằng đáp án lấy từ lớp text của chính các PDF đó.

    python -m scripts.eval_fields pages/public
    python -m scripts.eval_fields pages/public --weights model/vietocr/mix1500lr3.pth

Với mỗi PDF có lớp text tốt: đáp án là kết quả đọc lớp text; rồi vẽ trang thành ảnh, bỏ lớp text,
chạy đường OCR hai lần (ảnh sạch, ảnh giả lập bản scan) và so chỗ điền với đáp án, tính bằng mm.
PDF không có lớp text tốt thì chỉ chạy OCR và ghi ảnh ra out/fields-scan/ để xem bằng mắt.
"""
import argparse
import statistics
import time
import zlib
from pathlib import Path

from trat import pdf_text
from trat.layout_rules import find_fields
from trat.reader import PageReader, draw
from trat.scan import scan_like

MM_PER_PX = 25.4 / pdf_text.DPI
TOLERANCE_MM = 5


def distance(a, b) -> float | None:
    if not a or not b:
        return None
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 * MM_PER_PX


def compare(gold: dict, predicted: dict) -> dict:
    """Mỗi chỗ điền: đáp án có mà OCR không thấy, thấy nhưng lệch quá 5 mm, hay đoán sai còn trống hay đã có số."""
    result = {}
    for field, key in (("number", "point"), ("date", "point"), ("date", "month_point")):
        name = f"{field}.{key}"
        if not gold[field]:
            result[name] = "no gold" if not predicted[field] else "false found"
            continue
        if not predicted[field]:
            result[name] = "missed"
            continue
        gap = distance(gold[field][key], predicted[field].get(key))
        if gap is None:
            result[name] = "missed"
        elif gap > TOLERANCE_MM:
            result[name] = f"off {gap:.1f}mm"
        elif gold[field]["filled"] != predicted[field]["filled"]:
            result[name] = f"ok {gap:.1f}mm, filled wrong"
        else:
            result[name] = f"ok {gap:.1f}mm"
    return result


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--weights")
    args = parser.parse_args()

    reader = PageReader(args.weights)
    tally: dict[str, list[str]] = {}
    seconds = []
    for path in sorted(args.folder.glob("*.pdf")):
        page = pdf_text.open_pdf(path)[0]
        image = pdf_text.render(page)
        if not pdf_text.has_good_text(page):
            start = time.time()
            fields = find_fields(reader.pieces(image), image.width, image.height, image)
            seconds.append(time.time() - start)
            draw(image, fields, Path("out/fields-scan") / f"{path.stem}.png")
            print(f"{path.name[:32]:<32} scan, không có đáp án, xem out/fields-scan/")
            continue
        gold = find_fields(pdf_text.pieces(page), image.width, image.height)
        # seed lấy từ tên tệp qua crc32: hash() của Python đổi theo mỗi lần chạy, số đo sẽ nhảy lung tung
        seed = zlib.crc32(path.name.encode())
        variants = [("clean", image)] + [(f"scan{k}", scan_like(image, seed + k)) for k in range(3)]
        for variant, picture in variants:
            start = time.time()
            predicted = find_fields(reader.pieces(picture), picture.width, picture.height, picture)
            seconds.append(time.time() - start)
            verdict = compare(gold, predicted)
            for name, value in verdict.items():
                tally.setdefault(f"{variant.rstrip('0123456789')} {name}", []).append(value)
            print(f"{path.name[:32]:<32} {variant:<5} " + "  ".join(f"{k}: {v}" for k, v in verdict.items()))
    print()
    for name, values in tally.items():
        judged = [v for v in values if v != "no gold"]
        good = sum(v.startswith("ok") and "wrong" not in v for v in judged)
        print(f"{name:<24} đạt {good}/{len(judged)}")
    print(f"thời gian OCR phần đầu trang trên CPU: trung vị {statistics.median(seconds):.2f}s, lâu nhất {max(seconds):.2f}s")


if __name__ == "__main__":
    main()
