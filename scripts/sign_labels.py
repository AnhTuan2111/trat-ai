"""Dựng nhãn vùng ký số, con dấu, ô số, ô ngày từ PDF đã ký số của datasets/docs (issue #29).

    python -m scripts.sign_labels datasets/docs datasets/signzone --split datasets/docs/split-v5.json
    python -m scripts.sign_labels datasets/docs <thư mục tạm> --split ... --only 218104,218225   chạy thử vài văn bản

Phần mềm ký số đặt chữ ký, con dấu, số và ngày vào PDF thành ô (widget annotation), có bản dán chữ ký thành ảnh trong
trang. Vẽ trang không kèm form và bỏ ảnh chữ ký thì ra bản chưa ký, khung của các ô là đáp án. Mỗi trang có nhãn ghi một
ảnh PNG 150 dpi chưa ký vào <out>/img/ và một dòng vào <out>/labels.jsonl:
    {"image", "docid", "page", "split", "text", "size", "boxes": [{"label", "box", "source"}], "skip", "lines": [{"text", "box"}]}
skip: loại khung không tin được trên trang này (trat.signzone.unsure); bench không chấm, train không dùng trang đó.
text: trang có lớp text không; lines: các dòng của lớp text (bản scan thì rỗng), dùng cho luật mốc và để đo khung đè chữ.
Trang scan chỉ giữ ô số, ô ngày: dấu số đóng đè lên chữ ký tay đã scan, bỏ ô đi thì chữ ký tay vẫn còn.
Văn bản ngoài split thì vào train, trừ khi trùng số và cơ quan ban hành với một văn bản test. Thư mục ra đã có
labels.jsonl thì dừng, không ghi đè.
"""
import argparse
import json
from multiprocessing import Pool
from pathlib import Path

import numpy as np

from server.playground import rows_of
from trat import pdf_text
from trat.signzone import (bbox, classify_widget, erase, has_widgets, image_objects, merge, signature_images, unsure,
                           widgets)

OUT: Path


def page_lines(page) -> list[dict]:
    rows = rows_of(pdf_text.pieces(page))
    lines = []
    for row in rows:
        text = " ".join(q.text for q in row).strip()
        if text:
            box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row), max(q.box[3] for q in row)]
            lines.append({"text": text, "box": [round(v, 1) for v in box]})
    return lines


def label_doc(task) -> list[dict]:
    docid, path, split, signer = task
    try:
        pdf = pdf_text.open_pdf(path, forms=True)
    except Exception:
        return []
    rows = []
    for number in range(len(pdf)):
        page = pdf[number]
        # vẽ trang tốn thời gian (có văn bản vài trăm trang), nên chỉ vẽ trang có ô ký số hay ảnh nhúng
        widgets_here = has_widgets(page)
        if not widgets_here and not image_objects(page):
            continue
        text = pdf_text.has_good_text(page) or len(page.get_textpage().get_text_range().strip()) > 200
        lines = page_lines(page) if text else []
        images = signature_images(page, lines, signer)
        if not widgets_here and not images:
            continue
        signed = page.render(scale=pdf_text.DPI / 72, may_draw_forms=True).to_pil().convert("RGB")
        unsigned = page.render(scale=pdf_text.DPI / 72, may_draw_forms=False).to_pil().convert("RGB")
        size = (unsigned.width, unsigned.height)
        boxes = []
        for widget in widgets(page, signed, unsigned):
            for label, box in classify_widget(widget, size, lines, first_page=number == 0):
                # bản scan có dấu số đóng đè lên chữ ký tay: bỏ ô đi thì chữ ký tay vẫn còn trên ảnh, không ra bản
                # chưa ký, nên trang scan chỉ giữ ô số, ô ngày
                if text or label in ("number", "date"):
                    boxes.append({"label": label, "box": [round(v, 1) for v in box], "source": "widget"})
        if images:
            before = np.asarray(unsigned).astype(int)
            erase(page, [obj for obj, _, _ in images])
            unsigned = page.render(scale=pdf_text.DPI / 72, may_draw_forms=False).to_pil().convert("RGB")
            # ảnh chữ ký thường có lề trắng rộng: thu khung về phần mực thật, tức chỗ ảnh trang đổi khi bỏ ảnh
            changed = np.abs(before - np.asarray(unsigned).astype(int)).sum(axis=2) > 60
            for _, label, box in images:
                x0, y0 = max(int(box[0]), 0), max(int(box[1]), 0)
                tight = bbox(changed[y0:int(np.ceil(box[3])), x0:int(np.ceil(box[2]))], x0, y0)
                if tight:
                    boxes.append({"label": label, "box": [round(v, 1) for v in tight], "source": "image"})
        boxes = merge(boxes)
        if not boxes:
            continue
        name = f"{docid}-p{number + 1}.png"
        unsigned.save(OUT / "img" / name, optimize=True)
        rows.append({"image": f"img/{name}", "docid": docid, "page": number + 1, "pages": len(pdf), "split": split,
                     "text": bool(text), "size": list(size), "boxes": boxes, "skip": unsure(boxes), "lines": lines})
    pdf.close()
    return rows


def init(out: Path) -> None:
    global OUT
    OUT = out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--only", help="chỉ các docid này, cách nhau bằng dấu phẩy")
    parser.add_argument("--jobs", type=int, default=8)
    args = parser.parse_args()
    target = args.out / "labels.jsonl"
    if target.exists():
        raise SystemExit(f"{target} đã có, không ghi đè")
    (args.out / "img").mkdir(parents=True, exist_ok=True)
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    split = json.loads(args.split.read_text(encoding="utf-8"))
    where = {d: name for name, docs in split.items() for d in docs}
    test_keys = {(meta[d].get("number"), meta[d].get("issuer")) for d in split["test"] if d in meta}
    tasks = []
    for path in sorted((args.folder / "pdf").glob("*.pdf")):
        docid = path.stem
        part = where.get(docid)
        if part is None:
            row = meta.get(docid, {})
            if (row.get("number"), row.get("issuer")) in test_keys and len(row.get("number") or "") > 3:
                continue
            part = "train"
        tasks.append((docid, str(path), part, meta.get(docid, {}).get("signer") or ""))
    if args.only:
        tasks = [t for t in tasks if t[0] in set(args.only.split(","))]
    tasks = tasks[:args.limit] if args.limit else tasks
    count = {}
    with Pool(args.jobs, initializer=init, initargs=(args.out,)) as pool, open(target, "w", encoding="utf-8") as f:
        for rows in pool.imap_unordered(label_doc, tasks, chunksize=4):
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
                for box in row["boxes"]:
                    key = (row["split"], box["label"])
                    count[key] = count.get(key, 0) + 1
    for key in sorted(count):
        print(*key, count[key])


if __name__ == "__main__":
    main()
