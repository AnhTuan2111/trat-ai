"""So hai bản trat-ocr trên dòng số ký hiệu của các bản scan trong tập test.

    python -m scripts.bench_number_ocr datasets/docs --split datasets/docs/split-v5.json \
        --model v2=model/vietocr/mixgovdocs6000lr3.pth --model v3=model/vietocr/mixgovdocs2_6000lr3.pth \
        --out experiments/scores/number_ocr_bench.json

Bản scan là văn bản mà trang đầu không có lớp text dùng được (pdf_text.has_good_text). Trang đầu vẽ ở 200 dpi kèm lớp
form, vì con số của văn bản ký số nằm ở lớp đó, như ảnh hệ thống gửi sang. PP-OCR tìm các dòng ở 35% phía trên trang;
mỗi bản đọc mọi dòng đó, dòng số là dòng mà một trong các bản đọc ra mở đầu bằng "Số". Đáp án là số trên cổng
Chính phủ (meta.jsonl). Một bản tính là đúng khi phần sau "Số:" bỏ khoảng trắng trùng hẳn số trên cổng; "đúng phần ký
hiệu" là trùng phần từ dấu "/" đầu tiên, cho văn bản mà ảnh không có con số.
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium

from server.engine import Engine
from trat import pdf_text
from trat.docmodel import fold

TOP = 0.35
NUMBER = re.compile(r"^\s*so\s*[:.]")


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def after_label(text: str) -> str:
    return re.sub(r"^\s*số\s*[:.]?\s*", "", text, flags=re.I)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--model", action="append", required=True, help="nhãn=tệp weights")
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    models = dict(m.split("=", 1) for m in args.model)
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    test = json.loads(args.split.read_text(encoding="utf-8"))["test"]
    engine = Engine()
    readers = {label: engine.recognizer(path) for label, path in models.items()}
    rows = []
    for docid in test:
        path = args.folder / "pdf" / f"{docid}.pdf"
        gold = (meta.get(docid) or {}).get("number") or ""
        if not path.exists() or "/" not in gold:
            continue
        check = pdf_text.open_pdf(path)
        scanned = not pdf_text.has_good_text(check[0])
        check.close()
        if not scanned:
            continue
        pdf = pdfium.PdfDocument(path)
        pdf.init_forms()
        image = pdf[0].render(scale=args.dpi / 72, may_draw_forms=True).to_pil().convert("RGB")
        pdf.close()
        region = image.crop((0, 0, image.width, int(image.height * TOP)))
        polys = engine.detector().predict(np.array(region)[:, :, ::-1].copy())[0]["dt_polys"]
        crops = [region.crop((float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())))
                 for p in polys]
        if not crops:
            continue
        texts = {label: reader.predict_batch(crops) for label, reader in readers.items()}
        index = next((i for i in range(len(crops)) if any(NUMBER.match(fold(texts[l][i])) for l in readers)), None)
        if index is None:
            rows.append({"doc": docid, "gold": gold, "found": False})
            continue
        row = {"doc": docid, "gold": gold, "found": True}
        suffix = squash(gold[gold.index("/"):])
        for label in readers:
            got = squash(after_label(texts[label][index]))
            row[label] = {"text": texts[label][index], "exact": got == squash(gold), "suffix": got.endswith(suffix)}
        rows.append(row)
        print(docid, gold, "|", " | ".join(f"{l}: {row[l]['text']}" for l in readers), flush=True)
    found = [r for r in rows if r["found"]]
    scores = {label: {"exact": sum(r[label]["exact"] for r in found), "suffix": sum(r[label]["suffix"] for r in found),
                      "total": len(found)} for label in readers}
    report = {"scans": len(rows), "number_line_found": len(found), "dpi": args.dpi, "models": models, "scores": scores,
              "rows": rows}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(scores, ensure_ascii=False))


if __name__ == "__main__":
    main()
