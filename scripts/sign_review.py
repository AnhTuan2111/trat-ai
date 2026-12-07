"""Vẽ nhãn của scripts.sign_labels lên trang đã ký để soát bằng mắt (golden dataset, issue #29).

    python -m scripts.sign_review datasets/docs datasets/signzone <thư mục ảnh ra> [--split test] [--per-sheet 4] [--crop]
        [--labels datasets/signzone/gold.jsonl]

Mỗi trang một ô gồm hai nửa: trái là trang đã ký (vẽ kèm form) có khung nhãn, phải là ảnh chưa ký model sẽ thấy. Màu khung:
xanh lá chữ ký, đỏ con dấu, xanh dương ô số, cam ô ngày, tím ký nháy, xanh ngọc ô số và ngày của
văn bản chính ở phụ lục. Tên trang và số thứ tự dòng trong labels.jsonl ghi ở góc trên.
"""
import argparse
import json
from pathlib import Path

from PIL import Image, ImageDraw

from trat import pdf_text

COLORS = {"sign": (0, 170, 0), "seal": (220, 0, 0), "number": (0, 90, 230), "date": (240, 140, 0),
          "initial": (150, 0, 200), "ref": (0, 170, 170)}
SCALE = 0.5


def tile(folder: Path, root: Path, index: int, row: dict, crop: bool) -> Image.Image:
    pdf = pdf_text.open_pdf(folder / "pdf" / f"{row['docid']}.pdf", forms=True)
    signed = pdf[row["page"] - 1].render(scale=pdf_text.DPI / 72, may_draw_forms=True).to_pil().convert("RGB")
    pdf.close()
    pen = ImageDraw.Draw(signed)
    for box in row["boxes"]:
        pen.rectangle(box["box"], outline=COLORS[box["label"]], width=4)
    unsigned = Image.open(root / row["image"]).convert("RGB")
    if crop:
        # chỉ vùng quanh các khung, nới 25 mm, để một ảnh soát chứa được nhiều trang
        pad = 25 * pdf_text.DPI / 25.4
        area = (max(min(b["box"][0] for b in row["boxes"]) - pad, 0), max(min(b["box"][1] for b in row["boxes"]) - pad, 0),
                min(max(b["box"][2] for b in row["boxes"]) + pad, signed.width),
                min(max(b["box"][3] for b in row["boxes"]) + pad, signed.height))
        signed, unsigned = signed.crop(area), unsigned.crop(area)
        scale = min(1.0, 600 / signed.width, 400 / signed.height)
    else:
        scale = SCALE
    size = (max(int(signed.width * scale), 1), max(int(signed.height * scale), 1))
    out = Image.new("RGB", (size[0] * 2 + 10, size[1] + 24), "white")
    out.paste(signed.resize(size), (0, 24))
    out.paste(unsigned.resize(size), (size[0] + 10, 24))
    ImageDraw.Draw(out).text((4, 4), f"#{index} {row['docid']} p{row['page']} {'text' if row['text'] else 'scan'}",
                             fill=(200, 0, 200))
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--split")
    parser.add_argument("--per-sheet", type=int, default=4)
    parser.add_argument("--crop", action="store_true", help="chỉ vẽ vùng quanh các khung")
    parser.add_argument("--labels", type=Path, help="tệp nhãn khác labels.jsonl (như gold.jsonl), ảnh vẫn lấy ở root")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    source = args.labels or args.root / "labels.jsonl"
    rows = [(i, json.loads(l)) for i, l in enumerate(source.read_text(encoding="utf-8").splitlines())]
    rows = [(i, r) for i, r in rows if not args.split or r["split"] == args.split]
    for start in range(0, len(rows), args.per_sheet):
        tiles = [tile(args.folder, args.root, i, r, args.crop) for i, r in rows[start:start + args.per_sheet]]
        width, height = max(t.width for t in tiles), max(t.height for t in tiles)
        sheet = Image.new("RGB", (width * 2, height * ((len(tiles) + 1) // 2)), (235, 235, 235))
        for k, t in enumerate(tiles):
            sheet.paste(t, ((k % 2) * width, (k // 2) * height))
        sheet.save(args.out / f"sheet-{start // args.per_sheet:03d}.jpg", quality=80)
    print(f"{len(rows)} trang, ảnh ở {args.out}")


if __name__ == "__main__":
    main()
