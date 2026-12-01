"""Cắt dòng số ký hiệu ở trang đầu các bản scan để train trat-ocr (issue #26).

    python -m scripts.number_lines datasets/docs --split datasets/docs/split-v5.json --parts train,val \
        --weights model/vietocr/mixgovdocs2_6000lr3.pth --out datasets/numlines

Chỉ lấy văn bản thuộc các phần --parts của split (không bao giờ lấy tập test). Bản scan là văn bản mà trang đầu không có
lớp text dùng được. Trang đầu vẽ ở các mức --dpis kèm lớp form, vì có văn bản ký số ghi con số ở lớp đó. PP-OCR tìm
dòng ở 35% phía trên trang; dòng mà model --weights đọc ra mở đầu bằng "Số" và phần sau "Số:" giống số trên cổng Chính
phủ (difflib, bỏ khoảng trắng) từ --min-ratio thì cắt ra, label "Số: <số trên cổng>".
Ghi ảnh vào <out>/img và danh sách "đường dẫn<TAB>label" theo dạng của VietOCR vào <out>/<phần>.txt; thư mục --out đã có
thì dừng, không ghi đè.
"""
import argparse
import difflib
import json
import re
import unicodedata
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium

from server.engine import Engine
from trat import pdf_text
from trat.docmodel import fold

TOP = 0.35
NUMBER = re.compile(r"^\s*so\s*[:.]")
# số trên cổng đôi khi lẫn chữ Kirin trông giống chữ Latinh ("BCĐKРBMНH"); label như vậy dạy sai nên bỏ
LABEL = re.compile(r"^[0-9A-Za-zÀ-ÃÈ-ÊÌÍĐÒ-ÕÙÚÝĂĨŨƠƯẠ-ỹàáâãèéêìíđòóôõùúýăĩũơư/\-.&]+$")


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def after_label(text: str) -> str:
    return re.sub(r"^\s*số\s*[:.]?\s*", "", text, flags=re.I)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--parts", default="train,val")
    parser.add_argument("--weights", required=True)
    parser.add_argument("--dpis", default="150,200")
    parser.add_argument("--min-ratio", type=float, default=0.5)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    split = json.loads(args.split.read_text(encoding="utf-8"))
    parts = args.parts.split(",")
    if "test" in parts:
        raise SystemExit("không lấy tập test để train")
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    (args.out / "img").mkdir(parents=True)
    engine = Engine()
    reader = engine.recognizer(args.weights)
    dpis = [int(d) for d in args.dpis.split(",")]
    for part in parts:
        rows, skipped = [], 0
        for docid in split[part]:
            path = args.folder / "pdf" / f"{docid}.pdf"
            # cổng có chỗ gõ "Ð" (U+00D0) thay cho "Đ"
            gold = unicodedata.normalize("NFC", (meta.get(docid) or {}).get("number") or "").replace("\u00d0", "\u0110")
            gold = " ".join(gold.split())
            if not path.exists() or "/" not in gold or not LABEL.match(squash(gold)):
                continue
            check = pdf_text.open_pdf(path)
            scanned = not pdf_text.has_good_text(check[0])
            check.close()
            if not scanned:
                continue
            pdf = pdfium.PdfDocument(path)
            pdf.init_forms()
            for dpi in dpis:
                image = pdf[0].render(scale=dpi / 72, may_draw_forms=True).to_pil().convert("RGB")
                region = image.crop((0, 0, image.width, int(image.height * TOP)))
                polys = engine.detector().predict(np.array(region)[:, :, ::-1].copy())[0]["dt_polys"]
                boxes = [(float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))
                         for p in polys]
                crops = [region.crop(box) for box in boxes]
                texts = reader.predict_batch(crops) if crops else []
                index = next((i for i, t in enumerate(texts) if NUMBER.match(fold(t))), None)
                if index is None:
                    skipped += 1
                    continue
                ratio = difflib.SequenceMatcher(None, squash(after_label(texts[index])), squash(gold)).ratio()
                # ngắn hẳn so với số trên cổng là dòng bị xuống hàng ("13/2025/TTLT-BTP-BNG-"), label sẽ thừa chữ
                length = len(squash(after_label(texts[index]))) / len(squash(gold))
                if ratio < args.min_ratio or not 0.85 <= length <= 1.25:
                    skipped += 1
                    continue
                name = f"img/{docid}_{dpi}.png"
                crops[index].save(args.out / name)
                rows.append(f"{name}\tSố: {gold}")
            pdf.close()
        (args.out / f"{part}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        print(f"{part}: {len(rows)} dòng, bỏ {skipped}", flush=True)


if __name__ == "__main__":
    main()
