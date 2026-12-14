"""Golden dataset của trat-sign-layout theo đầu vào khi dùng thật (issue #47).

    python -m scripts.sign_layout_gold build datasets/docs <out> --tried <thư mục tệp đã thử>
    python -m scripts.sign_layout_gold sheet <out> <thư mục tờ soát> [--only id1,id2]
    python -m scripts.sign_layout_gold apply <out>          # áp <out>/review.json lên proposed.jsonl, ghi gold.jsonl

Mỗi mục là một tệp người dùng có thể tải lên trang Chạy thử (PDF hay ảnh) cùng trang đang xem. Đáp án nằm trên các
trang trang Chạy thử gửi cho trat-sign-layout (server.playground.layout_pages), theo phần trăm trang của ảnh trang
mà server vẽ ra (server/main.py page_image). Các nhóm đầu vào:
- pdf-text: PDF có lớp text của văn bản đã ký số, vẽ không kèm ô ký số như bản trình ký; trang đang xem là trang ký;
- pdf-form: một trang mẫu biểu chưa ký tách thành PDF riêng, giữ lớp text, như mẫu tải về từ web;
- pdf-scan: PDF scan văn bản đã ký tay, đóng dấu (không có lớp text), một tới bốn trang;
- image-signed: ảnh trang ký của văn bản đã ký số, có chữ ký, con dấu (ảnh chụp màn hình PNG hay ảnh web JPEG);
- image-form: ảnh trang mẫu biểu (ảnh xem trước vuông như các trang tải biểu mẫu, hay ảnh web JPEG);
- photo: ảnh chụp điện thoại một trang đã ký hay một trang mẫu biểu, nghiêng nhẹ trên nền bàn;
- tried: các tệp thật đã tải lên trang Chạy thử.
Văn bản lấy từ tập test của split-v5, không văn bản nào đã dùng để train model vùng ký hay bộ chấm ký nháy.

Quy ước đặt khung, áp cho mọi nhóm:
- sign: vùng đặt chữ ký, giữa dòng chức vụ (hay lời dặn "(Ký ...)") và dòng họ tên, rộng cỡ khối chức vụ; văn bản đã
  ký thì là chỗ chữ ký đang nằm;
- seal: con dấu, hình tròn đè lên phần trái chữ ký; mẫu biểu chỉ có khi lời dặn nhắc tới dấu;
- number: chỗ trống sau "Số:" tới trước dấu "/" đầu tiên (không có "/" thì hết dãy chấm, hay 15 mm);
- date: từ sau "ngày" tới trước "năm", phủ cả chỗ ghi ngày và tháng, dù đã điền hay còn trống;
- initial, ref: ô ký nháy, ô ghi số văn bản kèm theo, chỉ có ở văn bản ký số (lấy từ ô ký số).
Đáp án đề xuất lấy từ ô ký số (scripts.sign_labels.label_doc), luật mẫu biểu (scripts.sign_forms.propose) hay vết mực
đỏ của con dấu trên bản scan, rồi người soát sửa từng mục trong review.json:
    {"<id>": {"drop": "<lý do>"}}                                        bỏ mục
    {"<id>": {"set": {"<trang>": [{"label", "box"}]}, "why": "..."}}     thay đáp án của trang (đếm từ 1, box phần trăm)
    {"<id>": {"skip": {"<trang>": ["initial"]}, "lines": {...}}}        thêm loại không chấm, sửa đáp án dòng
"""
import argparse
import hashlib
import io
import json
import math
import random
import re
import shutil
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np
import pypdfium2
from PIL import Image, ImageDraw, ImageFont
from scipy import ndimage

from scripts import sign_labels
from scripts.bench_layout import gold as line_gold
from scripts.sign_forms import date_row_ok, left_chain, nfc, propose as form_propose, wanted
from server.playground import layout_page, layout_pages
from trat import pdf_text
from trat.layout_rules import rows as text_rows
from trat.scan import scan_like, user_variant
from trat.signzone import MM, has_widgets

GROUPS = {"pdf-text": 25, "pdf-form": 25, "pdf-scan": 25, "image-signed": 20, "image-form": 20, "photo": 10}
LABELS = ("sign", "seal", "number", "date", "initial", "ref")
COLORS = {"sign": (220, 30, 30), "seal": (230, 120, 0), "number": (20, 90, 220), "date": (0, 150, 80),
          "initial": (150, 40, 200), "ref": (90, 90, 90)}


# ---- khung theo quy ước

def percent(box, size) -> list[float]:
    w, h = size
    return [round(box[0] * 100 / w, 2), round(box[1] * 100 / h, 2), round(box[2] * 100 / w, 2), round(box[3] * 100 / h, 2)]


def page_mm(page) -> list[float]:
    w, h = page.get_size()
    return [round(w / 72 * 25.4, 1), round(h / 72 * 25.4, 1)]


def row_of(box, rows_):
    """Hàng chữ chứa khung (chồng theo chiều dọc, khung bắt đầu trong khoảng x của hàng)."""
    cy = (box[1] + box[3]) / 2
    best = None
    for r in rows_:
        if r.box[1] - 2 <= cy <= r.box[3] + 2 and r.box[0] - 5 * MM <= box[0] <= r.box[2] + 5 * MM:
            if best is None or abs((r.box[1] + r.box[3]) / 2 - cy) < abs((best.box[1] + best.box[3]) / 2 - cy):
                best = r
    return best


def blank_number(row) -> list[float] | None:
    m = re.search(r"s[o0]\s*[:;.]?", row.text)
    if not m:
        return None
    x0 = row.xs[m.end() - 1][1] + 0.5 * MM
    rest = row.text[m.end():]
    slash = rest.find("/")
    if slash >= 0:
        x1 = row.xs[m.end() + slash][0] - 0.3 * MM
    else:
        dots = re.match(r"[\s.…_]*", rest).end()
        x1 = row.xs[m.end() + dots - 1][1] if dots > 0 else x0 + 15 * MM
    if x1 - x0 < 3 * MM:
        x1 = x0 + 3 * MM
    return [x0, row.box[1], x1, row.box[3]]


def blank_date(row) -> list[float] | None:
    day = re.search(r"ngay", row.text)
    month = re.search(r"thang", row.text)
    year = re.search(r"nam", row.text[month.end():]) if month else None
    if not day or not month:
        return None
    x0 = row.xs[day.end() - 1][1] + 0.5 * MM
    if year:
        x1 = row.xs[month.end() + year.start()][0] - 0.5 * MM
    else:
        x1 = row.xs[month.start()][0] - 0.5 * MM
    if x1 - x0 < 3 * MM:
        x1 = x0 + 3 * MM
    return [x0, row.box[1], x1, row.box[3]]


def place_date(text: str) -> bool:
    """Dòng ngày của văn bản ("..., ngày ... tháng ... năm", "Ngày ... tháng ... năm" đầu dòng), không phải ngày trong câu
    ("cấp ngày ... tháng ...") hay ngày sinh. text đã bỏ dấu, viết thường."""
    at = text.find("ngay")
    before = text[:at].rstrip()
    return at >= 0 and (not before or before[-1] in ",.…_") and not re.search(r"nam\s*sinh", text)


def form_boxes(page, width, height) -> list[dict]:
    """Khung của trang mẫu biểu: chữ ký, con dấu theo scripts.sign_forms; ô số, ô ngày đặt lại theo quy ước chung. Ô ngày
    chỉ lấy ở dòng ngày của văn bản (place_date)."""
    boxes, _ = form_propose(page, width, height)
    rows_ = text_rows(pdf_text.pieces(page), width)
    out = []
    for b in boxes:
        if b["label"] in ("number", "date"):
            row = row_of(b["box"], rows_)
            if row and b["label"] == "date" and not place_date(row.text):
                continue
            fixed = (blank_number if b["label"] == "number" else blank_date)(row) if row else None
            if fixed is None:
                continue
            b = {**b, "box": fixed}
        out.append({"label": b["label"], "box": b["box"]})
    # luật mẫu biểu chỉ lấy một dòng ngày; dòng "..., ngày ... tháng ... năm ..." để trống ở chỗ khác (trên từng khối
    # ký) cũng là chỗ điền ngày
    pieces = pdf_text.pieces(page)
    for row in rows_:
        # "ngày" đi liền "tháng" (cách bằng chấm, gạch chân), để "Ngày, tháng, năm sinh:" không thành ô ngày
        if not re.search(r"ngay[\s.…_\d]+thang", row.text) or re.search(r"(?:tu|den)\s*ngay", row.text):
            continue
        if not place_date(row.text):
            continue
        if not date_row_ok(left_chain(row, pieces) + " " + " ".join(p.text for p in row.pieces)):
            continue
        box = blank_date(row)
        if box and not any(b["label"] == "date" and overlaps(b["box"], box) for b in out):
            out.append({"label": "date", "box": box})
    return out


def overlaps(a, b) -> bool:
    return min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])


def printed_fields(page, width, height, boxes) -> list[dict]:
    """Ô số, ô ngày của văn bản in sẵn số và ngày trong lớp text (không có ô ký số): chỗ số đang nằm sau "Số:", chỗ
    ngày đang nằm sau "ngày", ở 30% phía trên trang. Chỉ thêm loại chưa có trong boxes."""
    have = {b["label"] for b in boxes}
    out = []
    for row in text_rows(pdf_text.pieces(page), width):
        if row.box[1] > 0.3 * height:
            continue
        on_left = (row.box[0] + row.box[2]) / 2 < width / 2
        if "number" not in have and on_left and re.match(r"\s*s[o0]\s*[:;.]", row.text):
            box = blank_number(row)
            if box:
                out.append({"label": "number", "box": box})
                have.add("number")
        if "date" not in have and not on_left and re.search(r",\s*ngay\s*\d", row.text) and "thang" in row.text:
            # dòng địa danh "Hà Nội, ngày 04 tháng ...", không lấy câu văn dẫn "Quyết định số ... ngày 04 tháng ..."
            box = blank_date(row)
            if box:
                out.append({"label": "date", "box": box})
                have.add("date")
    return out


def red_ink(image: Image.Image) -> list[list[float]]:
    """Khung các cụm mực đỏ cỡ con dấu (22-55 mm) trên ảnh trang 150 dpi."""
    a = np.asarray(image.convert("RGB")).astype(int)
    red = (a[:, :, 0] > 120) & (a[:, :, 0] - a[:, :, 1] > 50) & (a[:, :, 0] - a[:, :, 2] > 40)
    red = ndimage.binary_closing(red, iterations=4)
    labels, _ = ndimage.label(red)
    out = []
    for sl in ndimage.find_objects(labels):
        h, w = sl[0].stop - sl[0].start, sl[1].stop - sl[1].start
        if 22 * MM <= w <= 55 * MM and 22 * MM <= h <= 55 * MM:
            out.append([sl[1].start, sl[0].start, sl[1].stop, sl[0].stop])
    return out


def scan_boxes(image: Image.Image) -> list[dict]:
    """Đề xuất trên bản scan đã ký: con dấu theo mực đỏ, chữ ký 55 mm đè lên nửa phải con dấu; người soát sửa lại."""
    out = []
    for s in red_ink(image):
        w = s[2] - s[0]
        out.append({"label": "seal", "box": s})
        out.append({"label": "sign", "box": [s[0] + 0.45 * w, s[1] + 0.1 * w, s[0] + 0.45 * w + 55 * MM, s[3] - 0.1 * w]})
    return out


def widget_boxes(path: Path, tmp: Path) -> dict[int, dict]:
    """Khung ô ký số theo trang (đếm từ 1) của scripts.sign_labels: {"boxes", "skip", "size"}."""
    sign_labels.init(tmp)
    (tmp / "img").mkdir(parents=True, exist_ok=True)
    return {r["page"]: {"boxes": [{"label": b["label"], "box": b["box"]} for b in r["boxes"]], "skip": r["skip"],
                        "size": r["size"]}
            for r in sign_labels.label_doc((path.stem, path, "test", ""))}


# ---- dựng các nhóm

def item(group, name, file, kind, docid, page, count, answers, skip, mm, lines=None, signers=None, note=""):
    return {"id": name, "group": group, "file": file, "kind": kind, "docid": docid, "page": page, "pages": count,
            "sent": layout_pages(count, page) if kind == "pdf" else [0], "answers": answers, "skip": skip, "mm": mm,
            "lines": lines or {}, "signers": signers or [], "note": note}


def save_image(image: Image.Image, path: Path, rng: random.Random) -> Path:
    if path.suffix == ".png":
        image.save(path, optimize=True)
    else:
        image.save(path, "JPEG", quality=rng.randint(70, 88))
    return path


def resized(image: Image.Image, width: int) -> Image.Image:
    return image.resize((width, round(image.height * width / image.width)), Image.LANCZOS)


def build(args):
    rng = random.Random(args.seed)
    out = args.out
    (out / "files").mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp())
    docs = args.docs
    split = json.loads((docs / "split-v5.json").read_text(encoding="utf-8"))
    meta = {json.loads(l)["docid"]: json.loads(l) for l in (docs / "meta.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    test = sorted(split["test"])
    rng.shuffle(test)
    items = []
    used = set()

    def pdf_path(d):
        return docs / "pdf" / f"{d}.pdf"

    # văn bản có lớp text đã ký số: pdf-text, image-signed, một phần photo
    signed_text, scans, forms = [], [], []
    for d in test:
        p = pdf_path(d)
        if not p.exists():
            continue
        try:
            pdf = pdf_text.open_pdf(p)
        except Exception:
            continue
        try:
            text = pdf_text.has_good_text(pdf[0])
            widget_pages = [i for i in range(len(pdf)) if has_widgets(pdf[i])]
            if text and widget_pages:
                signed_text.append(d)
            elif not text and widget_pages and len(pdf) <= 4:
                scans.append(d)
            if text:
                for i in range(len(pdf)):
                    if i not in widget_pages and wanted(nfc(pdf[i].get_textpage().get_text_range())):
                        forms.append((d, i))
        finally:
            pdf.close()
    print(f"{len(signed_text)} văn bản text đã ký, {len(scans)} bản scan 1-4 trang, {len(forms)} trang mẫu biểu", flush=True)

    consolidated = 0
    for d in signed_text:
        if len([x for x in items if x["group"] == "pdf-text"]) >= GROUPS["pdf-text"]:
            break
        if meta.get(d, {}).get("type") == "Văn bản hợp nhất":
            if consolidated >= 3:
                continue
            consolidated += 1
        wb = widget_boxes(pdf_path(d), tmp)
        sign_pages = sorted(n for n, r in wb.items() if any(b["label"] == "sign" for b in r["boxes"]))
        if not sign_pages:
            continue
        pdf = pdf_text.open_pdf(pdf_path(d))
        count, page = len(pdf), sign_pages[0] - 1
        sent = layout_pages(count, page)
        answers, skip, mm = {}, {}, {}
        layouts = {}
        for n in sent:
            size = pdf_text.render(pdf[n]).size
            layouts[n], _ = layout_page(n + 1, pdf_text.pieces(pdf[n]), *size)
            mm[str(n + 1)] = page_mm(pdf[n])
            r = wb.get(n + 1)
            boxes = r["boxes"] if r else []
            if n == 0:
                boxes = boxes + printed_fields(pdf[n], *size, boxes)
            answers[str(n + 1)] = [{"label": b["label"], "box": percent(b["box"], size)} for b in boxes]
            if r and r["skip"]:
                skip[str(n + 1)] = r["skip"]
        lines = line_gold(meta.get(d, {}), layouts[0], layouts[page]) if meta.get(d, {}).get("type") != "Văn bản hợp nhất" else {}
        pdf.close()
        name = f"pdf-text-{d}"
        shutil.copy2(pdf_path(d), out / "files" / f"{name}.pdf")
        items.append(item("pdf-text", name, f"files/{name}.pdf", "pdf", d, page, count, answers, skip, mm,
                          {k: v for k, v in lines.items() if k != "signer"}, [meta.get(d, {}).get("signer", "")]))
        used.add(d)
    print("pdf-text", len(items), flush=True)

    # ảnh trang ký của văn bản đã ký số, chữ ký và con dấu hiện trên ảnh
    for d in signed_text:
        if len([x for x in items if x["group"] in ("image-signed", "photo")]) >= GROUPS["image-signed"] + GROUPS["photo"] // 2:
            break
        if d in used or meta.get(d, {}).get("type") == "Văn bản hợp nhất":
            continue
        wb = widget_boxes(pdf_path(d), tmp)
        sign_pages = sorted(n for n, r in wb.items() if any(b["label"] == "sign" for b in r["boxes"]))
        if not sign_pages:
            continue
        n = sign_pages[0]
        pdf = pdf_text.open_pdf(pdf_path(d), forms=True)
        image = pdf_text.render(pdf[n - 1])
        mm_page = page_mm(pdf[n - 1])
        raw = wb[n]["boxes"] + printed_fields(pdf[n - 1], *wb[n]["size"], wb[n]["boxes"])
        pdf.close()
        boxes = [{"label": b["label"], "box": percent(b["box"], wb[n]["size"])} for b in raw]
        group = "image-signed" if len([x for x in items if x["group"] == "image-signed"]) < GROUPS["image-signed"] else "photo"
        name = f"{group}-{d}"
        if group == "photo":
            image, boxes, mm_page = photo(image, boxes, mm_page, rng)
            path = save_image(image, out / "files" / f"{name}.jpg", rng)
        elif rng.random() < 0.5:
            path = save_image(resized(image, rng.randint(800, 1240)), out / "files" / f"{name}.png", rng)
        else:
            path = save_image(resized(image, rng.randint(700, 1000)), out / "files" / f"{name}.jpg", rng)
        skip = {"1": wb[n]["skip"]} if wb[n]["skip"] else {}
        items.append(item(group, name, f"files/{path.name}", "image", d, 0, 1, {"1": boxes}, skip, {"1": mm_page}))
        used.add(d)
    print("image-signed, photo", len(items), flush=True)

    # trang mẫu biểu: pdf-form, image-form, phần còn lại của photo; mỗi văn bản tối đa một trang cho mỗi nhóm
    rng.shuffle(forms)
    by_doc = Counter()
    for d, i in forms:
        n_form = len([x for x in items if x["group"] == "pdf-form"])
        n_image = len([x for x in items if x["group"] == "image-form"])
        n_photo = len([x for x in items if x["group"] == "photo"])
        if n_form >= GROUPS["pdf-form"] and n_image >= GROUPS["image-form"] and n_photo >= GROUPS["photo"]:
            break
        if by_doc[d] >= 2:
            continue
        pdf = pdf_text.open_pdf(pdf_path(d))
        image = pdf_text.render(pdf[i])
        boxes = form_boxes(pdf[i], *image.size)
        mm_page = page_mm(pdf[i])
        if not 1 <= sum(b["label"] == "sign" for b in boxes) <= 2:
            pdf.close()
            continue
        boxes = [{"label": b["label"], "box": percent(b["box"], image.size)} for b in boxes]
        if n_form < GROUPS["pdf-form"] and by_doc[d] == 0:
            name = f"pdf-form-{d}-p{i + 1}"
            single = pypdfium2.PdfDocument.new()
            single.import_pages(pdf, [i])
            single.save(out / "files" / f"{name}.pdf")
            single.close()
            items.append(item("pdf-form", name, f"files/{name}.pdf", "pdf", d, 0, 1, {"1": boxes}, {"1": ["initial", "ref"]},
                              {"1": mm_page}))
        elif n_image < GROUPS["image-form"]:
            name = f"image-form-{d}-p{i + 1}"
            if rng.random() < 0.6:
                image, boxes, mm_page = thumbnail(image, boxes, mm_page, rng)
                path = save_image(image, out / "files" / f"{name}.png", rng)
            else:
                path = save_image(resized(image, rng.randint(600, 1000)), out / "files" / f"{name}.jpg", rng)
            items.append(item("image-form", name, f"files/{path.name}", "image", d, 0, 1, {"1": boxes},
                              {"1": ["initial", "ref"]}, {"1": mm_page}))
        elif n_photo < GROUPS["photo"]:
            name = f"photo-{d}-p{i + 1}"
            image, boxes, mm_page = photo(image, boxes, mm_page, rng)
            path = save_image(image, out / "files" / f"{name}.jpg", rng)
            items.append(item("photo", name, f"files/{path.name}", "image", d, 0, 1, {"1": boxes},
                              {"1": ["initial", "ref"]}, {"1": mm_page}))
        else:
            pdf.close()
            continue
        by_doc[d] += 1
        pdf.close()
    print("mẫu biểu", len(items), flush=True)

    # bản scan đã ký tay: ô số, ô ngày từ ô ký số, chữ ký và con dấu đề xuất theo mực đỏ
    for d in scans:
        if len([x for x in items if x["group"] == "pdf-scan"]) >= GROUPS["pdf-scan"]:
            break
        wb = widget_boxes(pdf_path(d), tmp)
        pdf = pdf_text.open_pdf(pdf_path(d))
        count = len(pdf)
        answers, mm = {}, {}
        page = count - 1
        for n in layout_pages(count, page):
            image = pdf_text.render(pdf[n])
            boxes = [b for b in (wb.get(n + 1) or {}).get("boxes", []) if b["label"] in ("number", "date")]
            boxes += scan_boxes(image)
            answers[str(n + 1)] = [{"label": b["label"], "box": percent(b["box"], image.size)} for b in boxes]
            mm[str(n + 1)] = page_mm(pdf[n])
        pdf.close()
        if not any(b["label"] == "sign" for v in answers.values() for b in v):
            continue
        name = f"pdf-scan-{d}"
        shutil.copy2(pdf_path(d), out / "files" / f"{name}.pdf")
        items.append(item("pdf-scan", name, f"files/{name}.pdf", "pdf", d, page, count, answers,
                          {k: ["initial", "ref"] for k in answers}, mm, signers=[meta.get(d, {}).get("signer", "")]))
    print("pdf-scan", len(items), flush=True)

    if args.tried:
        for path in sorted(p for p in args.tried.rglob("original.*")):
            name = f"tried-{path.parent.name}"
            target = out / "files" / f"{name}{path.suffix}"
            shutil.copy2(path, target)
            if path.suffix == ".pdf":
                pdf = pdf_text.open_pdf(path)
                count = len(pdf)
                answers, mm = {}, {}
                for n in layout_pages(count, 0):
                    image = pdf_text.render(pdf[n])
                    boxes = form_boxes(pdf[n], *image.size) if pdf_text.has_good_text(pdf[0]) else scan_boxes(image)
                    answers[str(n + 1)] = [{"label": b["label"], "box": percent(b["box"], image.size)} for b in boxes]
                    mm[str(n + 1)] = page_mm(pdf[n])
                pdf.close()
                items.append(item("tried", name, f"files/{target.name}", "pdf", "", 0, count, answers,
                                  {k: ["initial", "ref"] for k in answers}, mm))
            else:
                image = Image.open(path).convert("RGB")
                boxes = [{"label": b["label"], "box": percent(b["box"], image.size)} for b in scan_boxes(image)]
                items.append(item("tried", name, f"files/{target.name}", "image", "", 0, 1, {"1": boxes},
                                  {"1": ["initial", "ref"]}, {"1": [210.0, 297.0]}))
    shutil.rmtree(tmp, ignore_errors=True)
    (out / "proposed.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in items), encoding="utf-8")
    print(len(items), "mục", dict(Counter(x["group"] for x in items)))


def thumbnail(image, boxes, mm_page, rng):
    """Ảnh xem trước vuông của các trang tải biểu mẫu; khung đổi theo, mm là cỡ thật ứng với cả ảnh vuông."""
    pixels = [[b["box"][0] * image.width / 100, b["box"][1] * image.height / 100, b["box"][2] * image.width / 100,
               b["box"][3] * image.height / 100] for b in boxes]
    small, move = user_variant(image, "thumb", rng)
    out_boxes = []
    for b, px in zip(boxes, pixels):
        p0, p1 = move(px[0], px[1]), move(px[2], px[3])
        out_boxes.append({"label": b["label"], "box": percent([p0[0], p0[1], p1[0], p1[1]], small.size)})
    # cạnh ảnh vuông ứng với chiều dài nhất của trang
    longest = max(mm_page)
    return small, out_boxes, [longest, longest]


def photo(image, boxes, mm_page, rng):
    """Ảnh chụp: trang nghiêng trên nền bàn rồi thu về cỡ ảnh điện thoại gửi qua mạng xã hội."""
    pixels = [[b["box"][0] * image.width / 100, b["box"][1] * image.height / 100, b["box"][2] * image.width / 100,
               b["box"][3] * image.height / 100] for b in boxes]
    shot, move = user_variant(image, "photo", rng)
    width = rng.randint(1000, 1500)
    k = width / shot.width
    shot = resized(shot, width)
    out_boxes = []
    for b, px in zip(boxes, pixels):
        pts = [move(px[0], px[1]), move(px[2], px[1]), move(px[0], px[3]), move(px[2], px[3])]
        box = [min(p[0] for p in pts) * k, min(p[1] for p in pts) * k, max(p[0] for p in pts) * k, max(p[1] for p in pts) * k]
        out_boxes.append({"label": b["label"], "box": percent(box, shot.size)})
    per_mm = image.width / mm_page[0] * k  # điểm ảnh mỗi mm trên ảnh chụp
    return shot, out_boxes, [round(shot.width / per_mm, 1), round(shot.height / per_mm, 1)]


# ---- tờ soát

def page_images(root: Path, x: dict) -> dict[int, Image.Image]:
    """Ảnh từng trang gửi đi, như server/main.py page_image(forms=False) vẽ."""
    path = root / x["file"]
    if x["kind"] == "image":
        return {1: Image.open(path).convert("RGB")}
    pdf = pdf_text.open_pdf(path)
    out = {n + 1: pdf_text.render(pdf[n]) for n in x["sent"]}
    pdf.close()
    return out


def font(size):
    for name in ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def draw_page(image: Image.Image, boxes: list[dict], height: int = 1300) -> Image.Image:
    k = height / image.height
    im = image.resize((round(image.width * k), height), Image.LANCZOS)
    d = ImageDraw.Draw(im)
    f = font(13)
    for g in range(5, 100, 5):
        x, y = im.width * g / 100, im.height * g / 100
        color = (120, 180, 255) if g % 10 else (60, 120, 255)
        d.line([(x, 0), (x, im.height)], fill=color, width=1)
        d.line([(0, y), (im.width, y)], fill=color, width=1)
        d.text((x + 2, 2), str(g), fill=(0, 0, 200), font=f)
        d.text((2, y + 2), str(g), fill=(0, 0, 200), font=f)
    for b in boxes:
        x0, y0, x1, y1 = [v * s / 100 for v, s in zip(b["box"], (im.width, im.height) * 2)]
        d.rectangle([x0, y0, x1, y1], outline=COLORS[b["label"]], width=3)
        d.text((x0, y1 + 1), b["label"], fill=COLORS[b["label"]], font=font(15))
    return im


def sheet(args):
    rows = [json.loads(l) for l in (args.out / "proposed.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    review = load_review(args.out)
    only = set(args.only.split(",")) if args.only else None
    args.dest.mkdir(parents=True, exist_ok=True)
    for x in rows:
        if only and x["id"] not in only:
            continue
        x = apply_one(x, review.get(x["id"], {}))
        if x is None:
            continue
        pages = page_images(args.out, x)
        tiles = [draw_page(img, x["answers"].get(str(n), [])) for n, img in sorted(pages.items())]
        w = sum(t.width for t in tiles) + 10 * len(tiles)
        canvas = Image.new("RGB", (w, 1340), "white")
        d = ImageDraw.Draw(canvas)
        d.text((4, 2), f'{x["id"]}  xem trang {x["page"] + 1}/{x["pages"]}  lines={x["lines"]}', fill=(0, 0, 0), font=font(16))
        xpos = 0
        for (n, _), t in zip(sorted(pages.items()), tiles):
            canvas.paste(t, (xpos, 30))
            d.text((xpos + 4, 1318), f"trang {n}", fill=(0, 0, 0), font=font(16))
            xpos += t.width + 10
        canvas.save(args.dest / f'{x["id"]}.png')
    print("xong")


# ---- áp kết quả soát

def load_review(root: Path) -> dict:
    path = root / "review.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def apply_one(x: dict, r: dict) -> dict | None:
    if r.get("drop"):
        return None
    x = json.loads(json.dumps(x))
    for page, boxes in (r.get("set") or {}).items():
        x["answers"][page] = boxes
    for page, labels in (r.get("skip") or {}).items():
        x["skip"][page] = sorted(set(x["skip"].get(page, [])) | set(labels))
    for page, size in (r.get("mm") or {}).items():
        x["mm"][page] = size
    if "lines" in r:
        x["lines"] = r["lines"]
    if "page" in r:
        x["page"] = r["page"]
        x["sent"] = layout_pages(x["pages"], x["page"]) if x["kind"] == "pdf" else [0]
    if r.get("why"):
        x["note"] = r["why"]
    return x


def apply(args):
    rows = [json.loads(l) for l in (args.out / "proposed.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    review = load_review(args.out)
    kept = [y for y in (apply_one(x, review.get(x["id"], {})) for x in rows) if y is not None]
    (args.out / "gold.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in kept), encoding="utf-8")
    print(len(kept), "mục", dict(Counter(x["group"] for x in kept)),
          dict(Counter(b["label"] for x in kept for v in x["answers"].values() for b in v)))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["build", "sheet", "apply"])
    p.add_argument("a", type=Path)
    p.add_argument("b", type=Path, nargs="?")
    p.add_argument("--tried", type=Path)
    p.add_argument("--only")
    p.add_argument("--seed", type=int, default=47)
    a = p.parse_args()
    if a.cmd == "build":
        a.docs, a.out = a.a, a.b
        build(a)
    elif a.cmd == "sheet":
        a.out, a.dest = a.a, a.b
        sheet(a)
    else:
        a.out = a.a
        apply(a)


if __name__ == "__main__":
    main()
