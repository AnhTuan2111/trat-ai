"""Tính chỗ đặt mặc định của ô số, ô ngày cho trat.fill (issue #52), ghi ra trat/fill_defaults.json.

Model không tìm ra ô số hay ô ngày, tức văn bản không có dòng đó, thì Trát đặt cả dòng ở chỗ Nghị định 30 quy định: dòng
số dưới tên cơ quan ở cột trái, dòng ngày dưới Quốc hiệu, Tiêu ngữ ở cột phải. Toạ độ của hai chỗ ấy lấy từ golden
dataset của trat-sign-layout (datasets/signlayout/gold.jsonl, đáp án đã soát bằng mắt) thay vì gõ tay:
    slot  trung vị các ô số, ô ngày ở trang 1 (ô ngày chỉ lấy ô nằm trong 35% phía trên trang, tức dòng ngày ở phần đầu)
    line  trung vị khung cả hàng chứa các ô đó, đọc từ lớp text của tệp PDF có chữ
Chạy: python -m scripts.fill_defaults [--gold datasets/signlayout/gold.jsonl]
"""
import argparse
import json
import statistics
from pathlib import Path

from trat import ROOT, pdf_text
from trat.fill import DEFAULTS_PATH, row_at, text_rows


def median_box(boxes: list[list[float]]) -> list[float]:
    return [round(statistics.median(b[i] for b in boxes), 2) for i in range(4)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "datasets" / "signlayout" / "gold.jsonl"))
    args = parser.parse_args()
    gold = Path(args.gold)
    slots: dict[str, list] = {"NUMBER": [], "DATE": []}
    lines: dict[str, list] = {"NUMBER": [], "DATE": []}
    for raw_line in gold.read_text(encoding="utf-8").splitlines():
        item = json.loads(raw_line)
        found = {}
        for answer in item["answers"].get("1", []):
            kind = {"number": "NUMBER", "date": "DATE"}.get(answer["label"])
            if kind and (kind == "NUMBER" or answer["box"][1] < 35):
                slots[kind].append(answer["box"])
                found[kind] = answer["box"]
        if not found or item.get("kind") != "pdf":
            continue
        pdf = pdf_text.open_pdf(gold.parent / item["file"])
        page = pdf[0]
        image_w, image_h = (v * pdf_text.DPI / 72 for v in page.get_size())
        if pdf_text.has_good_text(page):
            rows = text_rows(pdf_text.pieces(page), image_w, image_h)
            for kind, box in found.items():
                row = row_at(rows, box)
                if row:
                    lines[kind].append(row.box)
        pdf.close()
    out = {"slot": {k: median_box(v) for k, v in slots.items()},
           "line": {k: median_box(v) for k, v in lines.items()},
           "count": {"slot": {k: len(v) for k, v in slots.items()}, "line": {k: len(v) for k, v in lines.items()}},
           "source": "datasets/signlayout/gold.jsonl, trang 1"}
    DEFAULTS_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
