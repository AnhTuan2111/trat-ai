"""Nhãn vùng ký trên trang đã ký, để trat-sign-layout đặt được vùng ký trên văn bản đã ký (issue #47).

    python -m scripts.sign_signed datasets/docs datasets/signzone <out> --split datasets/docs/split-v5.json
    python -m scripts.sign_signed --fields <out>     thêm ô số, ô ngày đọc bằng OCR cho trang 1 bản scan
    python -m scripts.sign_signed --hand <nhãn cũ> <out>     thêm khung chữ ký tay mực xanh cho trang scan của bộ nhãn cũ

Golden dataset của issue #47 cho thấy model chưa từng thấy trang có chữ ký: nhãn của scripts.sign_labels vẽ trang văn bản
ký số không kèm ô ký và bỏ ảnh chữ ký, còn trang scan chỉ có ô số, ô ngày dù trên ảnh vẫn còn chữ ký tay và con dấu.
Thư mục ra có hai loại dòng trong labels.jsonl, cùng khuôn với scripts.sign_labels:
- "variant": "signed": trang có lớp text vẽ kèm ô ký số và ảnh chữ ký (bản đã ký), khung lấy y nguyên dòng của
  <nhãn ký số>, ảnh JPEG;
- trang scan đã ký (không có lớp text), mọi trang của văn bản tới trang 30: mọi vết mực đỏ theo red_marks (con dấu kèm
  chữ ký 55 mm đè lên nửa phải con dấu như quy ước của golden dataset, dấu treo, dấu giáp lai, dấu mức độ khẩn), cộng ô
  số, ô ngày của dòng cũ nếu có. Trang không có vết đỏ, hay còn vết đỏ không xếp được loại, thì bỏ. Trang 1 chưa có ô số, ô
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


def red_clusters(image: Image.Image) -> tuple[np.ndarray, list[list[int]]]:
    """Mặt nạ mực đỏ của ảnh trang 150 dpi và khung các cụm đỏ rộng, cao trên 8 mm. Các cụm chồng lên nhau (vòng ngoài,
    quốc huy bên trong con dấu) gộp làm một."""
    a = np.asarray(image.convert("RGB")).astype(int)
    red = (a[:, :, 0] > 120) & (a[:, :, 0] - a[:, :, 1] > 50) & (a[:, :, 0] - a[:, :, 2] > 40)
    labels, _ = ndimage.label(ndimage.binary_closing(red, iterations=4))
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
    return red, boxes


def ring_cover(red: np.ndarray, box: list[int]) -> float:
    """Phần vòng tròn nội tiếp khung có mực đỏ: chia vòng thành 36 cung, đếm cung có ít nhất 3 điểm đỏ nằm trong dải 78%
    tới 105% bán kính. Con dấu tròn đo được 1,0; dấu "HỎA TỐC" hình mũi tên 0,25 tới 0,36; nửa con dấu ở mép trang dưới
    0,65 (soát tay 385 cụm đỏ trên mọi trang của hai mẫu 40 và 250 văn bản scan, issue #49)."""
    x0, y0, x1, y1 = box
    ys, xs = np.nonzero(red[y0:y1, x0:x1])
    if len(xs) == 0:
        return 0.0
    cx, cy, r = (x1 - x0) / 2, (y1 - y0) / 2, max(x1 - x0, y1 - y0) / 2
    d = np.hypot(xs - cx, ys - cy)
    band = (d > 0.78 * r) & (d < 1.05 * r)
    bins = np.histogram(np.arctan2(ys[band] - cy, xs[band] - cx), bins=36, range=(-np.pi, np.pi))[0]
    return float((bins >= 3).mean())


def red_marks(image: Image.Image) -> list[dict] | None:
    """Mọi vết mực đỏ trên trang scan đã ký, mỗi vết một loại:
    - seal: con dấu tròn, rộng và cao 22-55 mm, vòng ngoài phủ từ 80%; con dấu trong khối ký kèm khung chữ ký 55 mm bắt
      đầu ở 45% bề rộng con dấu, cao bằng 80% con dấu (quy ước golden dataset); dấu treo (tâm trong 25% trên, nửa trái
      trang, Nghị định 30/2020 đóng lên tên cơ quan ở đầu phụ lục) thì không có chữ ký;
    - seam: dấu giáp lai, phần con dấu chạm mép phải trang (cách mép dưới 5 mm), mép trái (dưới 3 mm, vì dấu "HỎA TỐC"
      có khi chỉ cách mép trái 4 mm), hay tâm nằm trong 15% bên phải trang (bản scan có lề trắng nên mép dấu cách mép
      ảnh tới 20 mm); các mảnh cùng một mép gộp theo merge_seams;
    - mark: dấu mức độ khẩn, mật ("HỎA TỐC", "KHẨN"), cụm đỏ rộng 15-60 mm, cao 12-45 mm, vòng ngoài phủ dưới 60%, ở nửa
      trên trang.
    Còn cụm đỏ không thuộc loại nào (thường là mảnh của con dấu mờ) thì trả None để bỏ cả trang, vì gắn nhãn thiếu sẽ dạy
    model coi con dấu là nền."""
    red, clusters = red_clusters(image)
    W, H = image.size
    out, seams = [], []
    for b in clusters:
        w, h = b[2] - b[0], b[3] - b[1]
        cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        cover = ring_cover(red, b)
        box = [float(v) for v in b]
        if 22 * MM <= w <= 55 * MM and 22 * MM <= h <= 55 * MM and 0.8 <= w / h <= 1.25 and cover >= 0.8:
            out.append({"label": "seal", "box": box})
            if not (cy < 0.25 * H and cx < 0.5 * W):
                out.append({"label": "sign", "box": [b[0] + 0.45 * w, b[1] + 0.1 * w, min(b[0] + 0.45 * w + 55 * MM, W),
                                                     b[3] - 0.1 * w]})
        elif b[0] < 3 * MM or b[2] > W - 5 * MM or cx > 0.85 * W:
            seams.append(box)
        elif 15 * MM <= w <= 60 * MM and 12 * MM <= h <= 45 * MM and cover < 0.6 and cy < 0.5 * H:
            out.append({"label": "mark", "box": box})
        else:
            return None
    return out + [{"label": "seam", "box": s} for s in merge_seams(seams)]


def merge_seams(seams: list[list[float]]) -> list[list[float]]:
    """Gộp các mảnh dấu giáp lai cùng một mép, xếp từ trên xuống: mảnh sau cách mảnh trước dưới 10 mm, hay gộp lại vẫn
    cao không quá 45 mm (một con dấu bị dòng chữ cắt làm hai mảnh xa nhau), thì là một con dấu."""
    out = []
    for side in (0, 1):
        group = sorted((s for s in seams if (s[0] < 10 * MM) != bool(side)), key=lambda s: s[1])
        while group:
            s = group.pop(0)
            while group and (group[0][1] - s[3] < 10 * MM or max(s[3], group[0][3]) - s[1] <= 45 * MM):
                t = group.pop(0)
                s = [min(s[0], t[0]), s[1], max(s[2], t[2]), max(s[3], t[3])]
            out.append(s)
    return out


def blue_signs(image: Image.Image) -> list[dict]:
    """Chữ ký tay mực xanh ở trang scan không có con dấu (bản sao, văn bản hợp nhất): gom các nét xanh cách nhau dưới 12
    mm thành nhóm, giữ nhóm rộng trên 20 mm, cao trên 6 mm, nằm dưới 25% đầu trang (trên đó là số, ngày viết tay), nới 3
    mm. Bỏ ký nháy: nhóm bắt đầu dưới 88% chiều cao trang (ký nháy ở góc dưới) hay bên phải 72% bề rộng (ký nháy cuối
    dòng, cạnh chức danh); bỏ hình vẽ màu xanh (quốc huy, logo) khi nét xanh phủ trên 20% khung. Soát tay 98 nhóm trên
    241 trang scan cũ của bộ nhãn v2, issue #49: chữ ký thật bắt đầu tới 81% chiều cao và 67% bề rộng."""
    a = np.asarray(image.convert("RGB")).astype(int)
    H, W = a.shape[:2]
    blue = (a[:, :, 2] - a[:, :, 0] > 40) & (a[:, :, 2] - a[:, :, 1] > 15) & (a[:, :, 2] > 90)
    labels, _ = ndimage.label(ndimage.binary_dilation(blue, iterations=round(6 * MM)))
    out = []
    for s in ndimage.find_objects(labels):
        ys, xs = np.nonzero(blue[s])
        if len(xs) == 0:
            continue
        x0, x1 = s[1].start + xs.min(), s[1].start + xs.max()
        y0, y1 = s[0].start + ys.min(), s[0].start + ys.max()
        fill = blue[y0:y1 + 1, x0:x1 + 1].mean()
        if (x1 - x0 > 20 * MM and y1 - y0 > 6 * MM and 0.25 * H < y0 < 0.88 * H and x0 < 0.72 * W
                and fill < 0.2):
            out.append({"label": "sign", "box": [float(x0 - 3 * MM), float(y0 - 3 * MM), float(x1 + 3 * MM),
                                                  float(y1 + 3 * MM)]})
    return out


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower()).replace("đ", "d")
    return "".join(c for c in text if unicodedata.category(c) != "Mn")


def header_fields(lines: list[dict], width: int, height: int) -> list[dict]:
    """Ô số, ô ngày của bản scan theo các dòng OCR (chữ, khung pixel) ở 30% đầu trang, theo quy ước golden dataset: ô số
    từ sau "Số:" tới trước dấu "/" đầu tiên, ô ngày từ sau "ngày" tới trước "năm" (phủ cả ngày và tháng). Vị trí trong
    dòng ước theo số ký tự."""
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
        year = re.search(r"\bnam\b", t[m.end():]) if m and "thang" in t[m.end():] else None
        if "date" not in out and year:
            out["date"] = span(line, m.end(), m.end() + year.start())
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


def add_hand(labels: Path, root: Path) -> None:
    """Thêm vào labels.jsonl của <root> bản có khung chữ ký tay mực xanh (blue_signs) của các dòng scan trong <labels> (bộ
    nhãn cũ, ví dụ m1 của trat-sign-layout v2): nhãn cũ chỉ có ô số, ô ngày dù trên ảnh có chữ ký, nên model học chữ ký
    là nền. Dòng thêm vào cùng docid, trang nên scripts.train_signzone lấy nó thay dòng cũ."""
    done = {(r["docid"], r["page"]) for r in read_jsonl(root / "labels.jsonl")}
    rows = []
    for row in read_jsonl(labels / "labels.jsonl"):
        if row["text"] or row["split"] == "test" or (row["docid"], row["page"]) in done:
            continue
        image = Image.open(labels / row["image"]).convert("RGB")
        found = blue_signs(image)
        if not found:
            continue
        name = f"{row['docid']}-p{row['page']}-hand.png"
        image.save(root / "img" / name)
        boxes = [b for b in row["boxes"] if b["label"] != "sign"]
        boxes += [{**b, "box": [round(v, 1) for v in b["box"]], "source": "blue-ink"} for b in found]
        rows.append({**row, "image": f"img/{name}", "boxes": boxes})
    with open(root / "labels.jsonl", "a", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    print("thêm", len(rows), "trang scan có chữ ký tay,", sum(len(r["boxes"]) for r in rows), "khung")


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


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
        for number in range(len(pdf)):
            image = pdf[number].render(scale=pdf_text.DPI / 72, may_draw_forms=False).to_pil().convert("RGB")
            boxes = red_marks(image)
            if not boxes or len(boxes) > 12:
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
    if sys.argv[1:2] == ["--hand"]:
        add_hand(Path(sys.argv[2]), Path(sys.argv[3]))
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
