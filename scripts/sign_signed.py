"""Nhãn vùng ký trên trang đã ký, để trat-sign-layout đặt được vùng ký trên văn bản đã ký (issue #47).

    python -m scripts.sign_signed datasets/docs datasets/signzone <out> --split datasets/docs/split-v5.json
    python -m scripts.sign_signed --fields <out>     thêm ô số, ô ngày đọc bằng OCR cho trang 1 bản scan

Golden dataset của issue #47 cho thấy model chưa từng thấy trang có chữ ký: nhãn của scripts.sign_labels vẽ trang văn bản
ký số không kèm ô ký và bỏ ảnh chữ ký, còn trang scan chỉ có ô số, ô ngày dù trên ảnh vẫn còn chữ ký tay và con dấu.
Thư mục ra có hai loại dòng trong labels.jsonl, cùng khuôn với scripts.sign_labels:
- "variant": "signed": trang có lớp text vẽ kèm ô ký số và ảnh chữ ký (bản đã ký), khung lấy y nguyên dòng của
  <nhãn ký số>, ảnh JPEG;
- trang scan đã ký (không có lớp text) ở ba trang cuối văn bản: con dấu theo vết mực đỏ (seal_boxes), chữ ký 55 mm đè
  lên nửa phải con dấu như quy ước của golden dataset, cộng ô số, ô ngày của dòng cũ nếu có. Trang 1 chưa có ô số, ô
  ngày thì --fields đọc đầu trang bằng trat-ocr (header_fields). Dòng này cùng docid, trang với
  dòng scan cũ của <nhãn ký số> thì scripts.train_signzone lấy dòng này thay dòng cũ.
Chỉ lấy văn bản thuộc train, val của split (văn bản ngoài split vào train, trừ khi trùng số và cơ quan ban hành với văn
bản test), nên golden dataset (văn bản test) không lẫn vào. Thư mục ra đã có labels.jsonl thì dừng.
"""
import argparse
import json
import re
import sys
import unicodedata
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image
from scipy import ndimage

from trat import pdf_text
from trat.signzone import MM

OUT: Path
OLD: dict


def seal_boxes(image: Image.Image) -> list[list[float]]:
    """Khung con dấu trên ảnh trang 150 dpi: cụm mực đỏ gần tròn, rộng 22-55 mm, tâm ở dưới 15% đầu trang (trang cuối có
    khi chỉ còn khối ký ở đầu trang). Dấu "HỎA TỐC", "KHẨN" là hình mũi tên dẹt, dòng họ tên in đỏ thì dài, dấu giáp lai ở
    mép chỉ còn nửa vòng, nên đều bị loại theo tỉ lệ rộng cao. Các cụm chồng lên nhau (vòng ngoài, quốc huy bên trong) gộp làm một."""
    a = np.asarray(image.convert("RGB")).astype(int)
    red = (a[:, :, 0] > 120) & (a[:, :, 0] - a[:, :, 1] > 50) & (a[:, :, 0] - a[:, :, 2] > 40)
    red = ndimage.binary_closing(red, iterations=4)
    labels, _ = ndimage.label(red)
    boxes = [[s[1].start, s[0].start, s[1].stop, s[0].stop] for s in ndimage.find_objects(labels)
             if (s[1].stop - s[1].start) > 8 * MM and (s[0].stop - s[0].start) > 8 * MM]
    merged = True
    while merged:
        merged = False
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                p, q = boxes[i], boxes[j]
                if min(p[2], q[2]) > max(p[0], q[0]) and min(p[3], q[3]) > max(p[1], q[1]):
                    boxes[i] = [min(p[0], q[0]), min(p[1], q[1]), max(p[2], q[2]), max(p[3], q[3])]
                    del boxes[j]
                    merged = True
                    break
            if merged:
                break
    out = []
    for b in boxes:
        w, h = b[2] - b[0], b[3] - b[1]
        if 22 * MM <= w <= 55 * MM and 22 * MM <= h <= 55 * MM and 0.8 <= w / h <= 1.25 and (b[1] + b[3]) / 2 > 0.15 * image.height:
            out.append([float(v) for v in b])
    return out


def scan_boxes(image: Image.Image) -> list[dict]:
    """Con dấu theo seal_boxes, chữ ký 55 mm bắt đầu ở 45% bề rộng con dấu, cao bằng 80% con dấu."""
    out = []
    for s in seal_boxes(image):
        w = s[2] - s[0]
        out.append({"label": "seal", "box": s})
        out.append({"label": "sign", "box": [s[0] + 0.45 * w, s[1] + 0.1 * w, min(s[0] + 0.45 * w + 55 * MM, image.width),
                                             s[3] - 0.1 * w]})
    return out


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def header_fields(lines: list[dict], width: int, height: int) -> list[dict]:
    """Ô số, ô ngày của bản scan theo các dòng OCR (chữ, khung pixel) ở 30% đầu trang, theo quy ước golden dataset: ô số
    từ sau "Số:" tới trước dấu "/" đầu tiên, ô ngày từ sau "ngày" tới trước "tháng" (bản scan đã điền ngày tháng). Vị
    trí trong dòng ước theo số ký tự; trên 25 bản scan của golden dataset, tâm khung nằm trong đáp án 25/25 ô số, 25/25
    ô ngày."""
    def span(line, a, b):
        x0, y0, x1, y1 = line["box"]
        n = max(len(line["text"]), 1)
        return [round(x0 + (x1 - x0) * a / n, 1), round(y0 - 0.003 * height, 1), round(x0 + (x1 - x0) * b / n, 1),
                round(y1 + 0.003 * height, 1)]

    out = {}
    for line in sorted(lines, key=lambda l: l["box"][1]):
        if line["box"][1] > 0.3 * height:
            continue
        t = fold(line["text"])
        m = re.match(r"\s*s[o0]\s*:?\s*", t)
        if "number" not in out and m and "/" in t[m.end():] and line["box"][2] < 0.6 * width:
            out["number"] = span(line, m.end(), t.index("/", m.end()))
        m = re.search(r",\s*ngay\s*", t)
        if "date" not in out and m and "thang" in t[m.end():]:
            out["date"] = span(line, m.end(), t.index("thang", m.end()))
    return [{"label": k, "box": v, "source": "ocr"} for k, v in out.items()]


def add_fields(root: Path) -> None:
    """Thêm ô số, ô ngày cho dòng scan trang 1 chưa có, ghi lại labels.jsonl (bản cũ giữ ở labels.jsonl.bak)."""
    from server import provider
    from server.engine import Engine
    provider.engine = Engine()
    path = root / "labels.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    added = 0
    for row in rows:
        if row["text"] or row["page"] != 1 or any(b["label"] in ("number", "date") for b in row["boxes"]):
            continue
        image = Image.open(root / row["image"]).convert("RGB")
        lines, _ = provider.ocr_page(image)
        found = header_fields([l for l in lines if l["text"].strip()], *image.size)
        row["boxes"] += found
        added += len(found)
    path.with_suffix(".jsonl.bak").write_text(path.read_text(encoding="utf-8"), encoding="utf-8")
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print("đã thêm", added, "ô số, ô ngày")


def signed_text(row: dict) -> dict | None:
    """Bản đã ký của một dòng trang có lớp text: vẽ kèm ô ký số, giữ khung."""
    pdf = pdf_text.open_pdf(Path(DOCS) / "pdf" / f"{row['docid']}.pdf", forms=True)
    try:
        page = pdf[row["page"] - 1]
        image = page.render(scale=pdf_text.DPI / 72, may_draw_forms=True).to_pil().convert("RGB")
    finally:
        pdf.close()
    if list(image.size) != row["size"]:
        return None
    name = f"{row['docid']}-p{row['page']}-signed.jpg"
    image.save(OUT / "img" / name, quality=90)
    return {**row, "image": f"img/{name}", "variant": "signed"}


def scan_doc(task) -> list[dict]:
    docid, split = task
    try:
        pdf = pdf_text.open_pdf(Path(DOCS) / "pdf" / f"{docid}.pdf", forms=False)
    except Exception:
        return []
    rows = []
    try:
        if len(pdf) > 30 or pdf_text.has_good_text(pdf[0]) or len(pdf[0].get_textpage().get_text_range().strip()) > 200:
            return []
        for number in range(max(len(pdf) - 3, 0), len(pdf)):
            image = pdf[number].render(scale=pdf_text.DPI / 72, may_draw_forms=False).to_pil().convert("RGB")
            boxes = scan_boxes(image)
            if not boxes or len(boxes) > 4:
                continue
            old = OLD.get((docid, number + 1))
            boxes = [{**b, "box": [round(v, 1) for v in b["box"]], "source": "red-ink"} for b in boxes]
            boxes += [b for b in (old or {}).get("boxes", []) if b["label"] in ("number", "date")]
            name = f"{docid}-p{number + 1}-scan.jpg"
            image.save(OUT / "img" / name, quality=90)
            rows.append({"image": f"img/{name}", "docid": docid, "page": number + 1, "pages": len(pdf), "split": split,
                         "text": False, "size": list(image.size), "boxes": boxes, "skip": [], "lines": []})
    finally:
        pdf.close()
    return rows


def init(out: Path, docs: str, old: dict) -> None:
    global OUT, DOCS, OLD
    OUT, DOCS, OLD = out, docs, old


def text_task(row):
    try:
        return signed_text(row)
    except Exception:
        return None


def main() -> None:
    if sys.argv[1:2] == ["--fields"]:
        add_fields(Path(sys.argv[2]))
        return
    parser = argparse.ArgumentParser()
    parser.add_argument("docs", type=Path)
    parser.add_argument("labels", type=Path, help="thư mục nhãn ký số của scripts.sign_labels")
    parser.add_argument("out", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--jobs", type=int, default=8)
    parser.add_argument("--limit", type=int, help="chỉ chừng này văn bản scan, để chạy thử")
    args = parser.parse_args()
    if (args.out / "labels.jsonl").exists():
        raise SystemExit(f"{args.out / 'labels.jsonl'} đã có, không ghi đè")
    (args.out / "img").mkdir(parents=True, exist_ok=True)
    old_rows = [json.loads(l) for l in (args.labels / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    old = {(r["docid"], r["page"]): r for r in old_rows}
    meta = {}
    for line in (args.docs / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    split = json.loads(args.split.read_text(encoding="utf-8"))
    where = {d: name for name, docs in split.items() for d in docs}
    test_keys = {(meta[d].get("number"), meta[d].get("issuer")) for d in split["test"] if d in meta}
    tasks = []
    for path in sorted((args.docs / "pdf").glob("*.pdf")):
        part = where.get(path.stem)
        if part is None:
            row = meta.get(path.stem, {})
            if (row.get("number"), row.get("issuer")) in test_keys and len(row.get("number") or "") > 3:
                continue
            part = "train"
        if part != "test":
            tasks.append((path.stem, part))
    tasks = tasks[:args.limit] if args.limit else tasks
    text_rows = [r for r in old_rows if r["split"] != "test" and r["text"] and r["boxes"]]
    with Pool(args.jobs, initializer=init, initargs=(args.out, str(args.docs), old)) as pool:
        signed = [r for r in pool.imap(text_task, text_rows if not args.limit else text_rows[:args.limit], chunksize=8) if r]
        print("trang có lớp text, bản đã ký:", len(signed), flush=True)
        scans = [r for rows in pool.imap_unordered(scan_doc, tasks, chunksize=4) for r in rows]
        print("trang scan có con dấu:", len(scans), flush=True)
    with open(args.out / "labels.jsonl", "w", encoding="utf-8") as f:
        for row in signed + scans:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
