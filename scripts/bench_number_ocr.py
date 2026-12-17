"""So hai bản trat-ocr trên dòng số ký hiệu của các bản scan trong tập test.

    python -m scripts.bench_number_ocr datasets/docs --split datasets/docs/split-v5.json \
        --model v2=model/vietocr/mixgovdocs6000lr3.pth --model v3=model/vietocr/mixgovdocs2_6000lr3.pth \
        --jobs 3 --out experiments/scores/number_ocr_bench.json

Bản scan là văn bản mà trang đầu không có lớp text dùng được (pdf_text.has_good_text). Trang đầu vẽ bằng pdfium ở --dpi
(hệ thống vẽ bằng PDFBox, mặc định 150 dpi, nén JPEG) kèm lớp form, vì có văn bản ký số ghi con số ở lớp đó. PP-OCR tìm
các dòng ở 35% phía trên trang; mỗi bản đọc mọi dòng đó, dòng số là dòng mà một trong các bản đọc ra mở đầu bằng "Số".
Đáp án là số trên cổng Chính phủ (meta.jsonl). Một bản tính là đúng khi phần sau "Số:" bỏ khoảng trắng trùng hẳn số trên
cổng; "đúng phần ký hiệu" là trùng phần từ dấu "/" đầu tiên, cho văn bản mà ảnh không có con số.

--jobs chia văn bản cho nhiều tiến trình, mỗi tiến trình nạp riêng mọi model nên tốn khoảng 1,4 GB RAM. Chấm xong văn bản
nào thì ghi ngay vào <out>.partial.jsonl; chạy lại cùng lệnh thì bỏ qua văn bản đã chấm. Chấm hết thì ghi --out rồi xoá
tệp dở. --out đã có thì dừng, không ghi đè.
"""
import argparse
import json
import multiprocessing
import os
import re
import unicodedata
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium

from trat import pdf_text
from trat.docmodel import fold
from trat.provenance import snapshot

TOP = 0.35
NUMBER = re.compile(r"^\s*so\s*[:.]")

_worker = {}


def squash(text: str) -> str:
    return re.sub(r"\s+", "", text)


def after_label(text: str) -> str:
    return re.sub(r"^\s*số\s*[:.]?\s*", "", text, flags=re.I)


def start_worker(models: dict, dpi: int, threads: int | None) -> None:
    import torch

    from server.engine import Engine

    if threads:
        torch.set_num_threads(threads)
    engine = Engine()
    _worker.update(engine=engine, dpi=dpi, readers={label: engine.recognizer(path) for label, path in models.items()})


def read_doc(task: tuple[str, str, str]) -> dict:
    """Chấm một văn bản. Trả {"doc", "skip": True} khi văn bản không phải bản scan hay trang không có dòng nào."""
    docid, path, gold = task
    engine, readers = _worker["engine"], _worker["readers"]
    check = pdf_text.open_pdf(Path(path))
    scanned = not pdf_text.has_good_text(check[0])
    check.close()
    if not scanned:
        return {"doc": docid, "skip": True}
    pdf = pdfium.PdfDocument(path)
    pdf.init_forms()
    image = pdf[0].render(scale=_worker["dpi"] / 72, may_draw_forms=True).to_pil().convert("RGB")
    pdf.close()
    region = image.crop((0, 0, image.width, int(image.height * TOP)))
    polys = engine.detector().predict(np.array(region)[:, :, ::-1].copy())[0]["dt_polys"]
    crops = [region.crop((float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max())))
             for p in polys]
    if not crops:
        return {"doc": docid, "skip": True}
    texts = {label: reader.predict_batch(crops) for label, reader in readers.items()}
    index = next((i for i in range(len(crops)) if any(NUMBER.match(fold(texts[l][i])) for l in readers)), None)
    if index is None:
        return {"doc": docid, "gold": gold, "found": False}
    row = {"doc": docid, "gold": gold, "found": True}
    suffix = squash(gold[gold.index("/"):])
    for label in readers:
        got = squash(after_label(texts[label][index]))
        row[label] = {"text": texts[label][index], "exact": got == squash(gold), "suffix": got.endswith(suffix)}
    return row


def load_partial(path: Path, header: dict) -> dict:
    """Các văn bản đã chấm ở lần chạy dở, theo docid. Dòng đầu tệp ghi model, dpi, split; khác lần này thì dừng.

    Dòng cuối có thể bị cụt khi máy tắt giữa lúc ghi; bỏ dòng đó rồi ghi lại tệp, để dòng nối thêm không dính vào nó.
    """
    if not path.exists():
        path.write_text(json.dumps(header, ensure_ascii=False) + "\n", encoding="utf-8")
        return {}
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            lines.append(json.loads(line))
        except json.JSONDecodeError:
            break
    if not lines or lines[0] != header:
        raise SystemExit(f"{path} là của lần chạy khác model, dpi hay split; đổi --out hay xoá tệp đó")
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in lines), encoding="utf-8")
    return {r["doc"]: r for r in lines[1:]}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--model", action="append", required=True, help="nhãn=tệp weights")
    parser.add_argument("--dpi", type=int, default=200)
    parser.add_argument("--jobs", type=int, default=1, help="số tiến trình chấm song song")
    parser.add_argument("--limit", type=int, help="chỉ chấm chừng này văn bản đầu, để thử")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    models = dict(m.split("=", 1) for m in args.model)
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    tasks = []
    for docid in json.loads(args.split.read_text(encoding="utf-8"))["test"]:
        path = args.folder / "pdf" / f"{docid}.pdf"
        # cổng có chỗ gõ "Ð" (U+00D0) thay cho "Đ"; hai chữ nhìn giống nhau nên không tính là đọc sai
        gold = unicodedata.normalize("NFC", (meta.get(docid) or {}).get("number") or "").replace("Ð", "Đ")
        if path.exists() and "/" in gold:
            tasks.append((docid, str(path), gold))
    tasks = tasks[:args.limit]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    partial = args.out.with_name(args.out.name + ".partial.jsonl")
    done = load_partial(partial, {"models": models, "dpi": args.dpi, "split": args.split.as_posix()})
    todo = [t for t in tasks if t[0] not in done]
    print(f"{len(tasks)} văn bản, đã chấm {len(tasks) - len(todo)}, còn {len(todo)}", flush=True)
    if todo:
        # để nguyên số luồng khi chạy một tiến trình, như trước khi có --jobs
        threads = max(1, (os.cpu_count() or 2) // 2 // args.jobs) if args.jobs > 1 else None
        with (multiprocessing.get_context("spawn").Pool(args.jobs, start_worker, (models, args.dpi, threads)) as pool,
              partial.open("a", encoding="utf-8") as file):
            for row in pool.imap_unordered(read_doc, todo):
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
                file.flush()
                done[row["doc"]] = row
                if row.get("found"):
                    print(row["doc"], row["gold"], "|", " | ".join(f"{l}: {row[l]['text']}" for l in models), flush=True)
    rows = [done[docid] for docid, _, _ in tasks if not done[docid].get("skip")]
    found = [r for r in rows if r["found"]]
    scores = {label: {"exact": sum(r[label]["exact"] for r in found), "suffix": sum(r[label]["suffix"] for r in found),
                      "total": len(found)} for label in models}
    report = {"scans": len(rows), "number_line_found": len(found), "dpi": args.dpi, "models": models, "scores": scores,
              "rows": rows}
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    partial.unlink()
    print(json.dumps(scores, ensure_ascii=False))


if __name__ == "__main__":
    main()
