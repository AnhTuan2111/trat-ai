"""Bộ test vị trí ký giống văn bản thật: trang chưa ký (mẫu biểu, dự thảo) và các dạng ảnh người dùng hay tải lên.

    python -m scripts.sign_real pick datasets/docs datasets/signzone-real --per-doc 3
    python -m scripts.sign_real propose datasets/signzone-real datasets/docs   # dựng lại khung đề xuất
    python -m scripts.sign_real apply datasets/signzone-real datasets/docs     # áp review.json, ghi gold.jsonl
    python -m scripts.sign_real sheet datasets/signzone-real <thư mục ảnh soát>
    python -m scripts.sign_real variants datasets/signzone/gold.jsonl datasets/signzone-real   # bốn dạng ảnh
    python -m scripts.sign_real predict datasets/signzone-real/variants.jsonl <dự đoán.jsonl> --model <weights>

Golden dataset của issue #29 chỉ có văn bản đã ban hành, đáp án lấy từ chỗ phần mềm ký số đặt ô, nên nó không nói được
model chạy thế nào với văn bản đang trình ký: mẫu biểu chưa điền ("Số: .../...", "(Ký tên, đóng dấu)", không có họ tên),
dự thảo, ảnh chụp hay ảnh thu nhỏ. Bộ này lấy trang chưa ký trong văn bản tập test của split-v5 (không văn bản nào đã dùng
để train model vị trí ký), chọn trang có Nơi nhận mà chưa ký (không có ô ký số, có lời dặn "(Ký ...)" hay số, ngày còn để trống),\ndựng sẵn khung đề xuất bằng luật rồi người soát bằng mắt sửa từng trang trong review.json.

pick ghi <out>/pages.jsonl, mỗi dòng theo dạng gold.jsonl của scripts.sign_labels ("image", "docid", "page", "text",
"size", "boxes", "lines"), khung pixel ở 150 dpi. Khung đề xuất:
- sign: ô 60 mm dưới khối chức vụ, tính cả lời dặn "(Ký ...)" (label_sign); seal: một phần ba bên trái;
- number, date: chỗ trống sau "Số:" và sau "ngày" (trat.layout_rules.find_fields).
variants dựng từ mỗi trang đã soát ba dạng ảnh không có lớp text: scan giả lập (trat.scan), ảnh thu nhỏ vuông 700 điểm
ảnh như ảnh xem trước của các trang tải biểu mẫu, ảnh JPEG 72 dpi; khung đổi theo toạ độ ảnh mới.
"""
import argparse
import json
import random
import re
import unicodedata
from pathlib import Path

from PIL import Image, ImageDraw

from server.playground import rows_of
from trat import pdf_text
from trat.layout_rules import find_fields
from trat.signzone import MM, has_widgets, rule_seal

COLORS = {"sign": (0, 170, 0), "seal": (220, 0, 0), "number": (0, 90, 230), "date": (240, 140, 0),
          "initial": (150, 0, 200), "ref": (0, 170, 170)}
SIGN_HINT = re.compile(r"\((?:Ký|ký)[^)]{0,40}\)")
RECIPIENTS = re.compile(r"Nơi nhận")
BLANK_NUMBER = re.compile(r"Số\s*:?\s*[\.…\s]{2,}/|Số\s*:?\s*/")
BLANK_DATE = re.compile(r"ngày\s*[\.…]{2,}\s*tháng\s*[\.…]{2,}")


def lines_of(page) -> list[dict]:
    """Dòng của lớp text, gom như scripts.sign_labels để cùng dạng với gold.jsonl."""
    lines = []
    for row in rows_of(pdf_text.pieces(page)):
        text = unicodedata.normalize("NFC", " ".join(q.text for q in row)).strip()
        if text:
            box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row),
                   max(q.box[3] for q in row)]
            lines.append({"text": text, "box": [round(v, 1) for v in box]})
    return lines


def label_sign(lines: list[dict], width: float, height: float) -> list[float] | None:
    """Khung đề xuất cho vùng ký, để người soát sửa: như bước 2 của rule_sign_zone (khối chức vụ in hoa ở nửa phải) nhưng
    tính cả các dòng dặn "(Ký ...)" ngay dưới khối vào khối, để ô nằm dưới lời dặn chứ không đè lên nó."""
    titles = [l for l in lines if l["box"][0] > 0.35 * width and sum(c.isalpha() for c in l["text"]) >= 2
              and l["text"].upper() == l["text"] and l["box"][1] > 0.25 * height]
    if not titles:
        return None
    block = [titles[-1]]
    for line in reversed(titles[:-1]):  # khối chức vụ cuối trang, gom ngược lên
        if block[0]["box"][1] - line["box"][3] < 1.5 * (line["box"][3] - line["box"][1]):
            block.insert(0, line)
        else:
            break
    cx = (min(l["box"][0] for l in block) + max(l["box"][2] for l in block)) / 2
    bottom = max(l["box"][3] for l in block)
    for line in lines:  # lời dặn "(Ký tên, đóng dấu)" ngay dưới khối
        # lớp text hay gộp "(Ký tên, đóng dấu)" với "Nơi nhận:" cùng hàng thành một dòng, nên tìm trong cả dòng
        if (SIGN_HINT.search(line["text"]) and 0 <= line["box"][1] - bottom < 8 * MM
                and line["box"][0] - 5 <= cx <= line["box"][2] + 5):
            bottom = max(bottom, line["box"][3])
    below = [l for l in lines if l["box"][1] > bottom + 1 and l["box"][1] < bottom + 45 * MM
             and l["box"][0] - 5 <= cx <= l["box"][2] + 5]
    limit = min(l["box"][1] for l in below) - 1 * MM if below else bottom + 28 * MM
    w, h = 60 * MM, min(25 * MM, max(12 * MM, limit - bottom - 2 * MM))
    x = min(max(cx - w / 2, 0), width - w)
    return [round(x, 1), round(bottom + 1.5 * MM, 1), round(x + w, 1), round(bottom + 1.5 * MM + h, 1)]


def propose(lines: list[dict], pieces, width: float, height: float) -> list[dict]:
    boxes = []
    sign = label_sign(lines, width, height)
    if sign:
        boxes += [{"label": "sign", "box": sign, "source": "proposal"},
                  {"label": "seal", "box": [round(v, 1) for v in rule_seal(sign)], "source": "proposal"}]
    fields = find_fields(pieces, width, height)
    if fields.get("number"):
        x, _ = fields["number"]["point"]
        b = fields["number"]["box"]
        boxes.append({"label": "number", "box": [round(x, 1), b[1], round(x + 12 * MM, 1), b[3]], "source": "proposal"})
    if fields.get("date"):
        x, _ = fields["date"]["point"]
        b = fields["date"]["box"]
        boxes.append({"label": "date", "box": [round(x, 1), b[1], round(x + 8 * MM, 1), b[3]], "source": "proposal"})
    return boxes


def cmd_pick(args):
    split = json.loads((args.docs / "split-v5.json").read_text(encoding="utf-8"))
    rng = random.Random(args.seed)
    (args.out / "img").mkdir(parents=True, exist_ok=True)
    gold = {(json.loads(l)["docid"], json.loads(l)["page"])
            for l in (args.docs.parent / "signzone/gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()}
    # văn bản model vị trí ký chưa thấy: tập test, cộng văn bản không có trong mọi bộ nhãn đã train (--exclude)
    pool = set(split["test"])
    if args.exclude:
        used = set(json.loads(args.exclude.read_text(encoding="utf-8")))
        pool |= {p.stem for p in (args.docs / "pdf").glob("*.pdf")} - used - set(split["train"]) - set(split["val"])
    rows = []
    for docid in sorted(pool):
        if len(rows) >= args.max:
            break
        path = args.docs / f"pdf/{docid}.pdf"
        if not path.exists():
            continue
        try:
            pdf = pdf_text.open_pdf(path)
        except Exception:
            continue
        hits = []
        for i in range(len(pdf)):
            text = unicodedata.normalize("NFC", pdf[i].get_textpage().get_text_range())
            # trang văn bản hành chính (có Nơi nhận) chưa ký: có lời dặn "(Ký ...)", số hay ngày còn để trống; bỏ trang
            # đã có trong golden set và trang có ô ký số, vì đó là văn bản đã ban hành mà golden set đã chấm
            if (len(text) > 200 and RECIPIENTS.search(text) and (docid, i + 1) not in gold and not has_widgets(pdf[i])
                    and (SIGN_HINT.search(text) or BLANK_NUMBER.search(text) or BLANK_DATE.search(text))):
                hits.append(i)
        for i in sorted(rng.sample(hits, min(args.per_doc, len(hits)))):
            page = pdf[i]
            image = page.render(scale=pdf_text.DPI / 72).to_pil().convert("RGB")
            name = f"img/{docid}-p{i + 1}.png"
            image.save(args.out / name)
            width, height = image.size
            pieces = pdf_text.pieces(page)
            lines = lines_of(page)
            rows.append({"image": name, "docid": docid, "page": i + 1, "pages": len(pdf), "split": "test", "text": True,
                         "size": [width, height], "boxes": propose(lines, pieces, width, height), "skip": [],
                         "lines": lines, "variant": "pdf"})
        pdf.close()
    (args.out / "pages.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print(len(rows), "trang của", len({r["docid"] for r in rows}), "văn bản")


def cmd_propose(args):
    """Dựng lại khung đề xuất cho pages.jsonl (sau khi sửa label_sign), giữ nguyên trang đã chọn."""
    path = args.folder / "pages.jsonl"
    rows = [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    for row in rows:
        pdf = pdf_text.open_pdf(args.docs / f"pdf/{row['docid']}.pdf")
        width, height = row["size"]
        row["boxes"] = propose(row["lines"], pdf_text.pieces(pdf[row["page"] - 1]), width, height)
        pdf.close()
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    print("đã dựng lại khung cho", len(rows), "trang")


def transform(box, fn):
    """Khung sau phép biến đổi toạ độ fn(x, y): lấy khung bao bốn góc."""
    pts = [fn(box[0], box[1]), fn(box[2], box[1]), fn(box[0], box[3]), fn(box[2], box[3])]
    return [round(min(p[0] for p in pts), 1), round(min(p[1] for p in pts), 1),
            round(max(p[0] for p in pts), 1), round(max(p[1] for p in pts), 1)]


def make_variants(image: Image.Image, seed: int) -> dict:
    """Các dạng ảnh người dùng hay tải lên, mỗi dạng kèm hàm đổi toạ độ từ ảnh gốc 150 dpi sang ảnh mới."""
    import io
    import math
    from trat.scan import scan_like
    out = {}
    # ảnh xem trước vuông 700x700 của trang tải biểu mẫu: cả trang thu lại, căn giữa trên nền trắng
    k = 700 / max(image.size)
    thumb = Image.new("RGB", (700, 700), "white")
    small = image.resize((round(image.width * k), round(image.height * k)), Image.BILINEAR)
    ox = (700 - small.width) // 2
    thumb.paste(small, (ox, 0))
    out["thumb700"] = (thumb, lambda x, y: (x * k + ox, y * k))
    # JPEG 72 dpi chất lượng thấp, như ảnh chụp màn hình hay gửi qua Zalo
    k72 = 72 / 150
    buf = io.BytesIO()
    image.resize((round(image.width * k72), round(image.height * k72)), Image.BILINEAR).save(buf, "JPEG", quality=55)
    out["jpeg72"] = (Image.open(io.BytesIO(buf.getvalue())).convert("RGB"), lambda x, y: (x * k72, y * k72))
    # scan giả lập của trat.scan
    out["scan"] = (scan_like(image, seed), lambda x, y: (x, y))
    # ảnh chụp: nghiêng 1,5 độ, viền bàn xám quanh trang
    angle = math.radians(1.5 if seed % 2 else -1.5)
    pad = 60
    canvas = Image.new("RGB", (image.width + 2 * pad, image.height + 2 * pad), (120, 120, 120))
    canvas.paste(image, (pad, pad))
    cx, cy = canvas.width / 2, canvas.height / 2
    photo = canvas.rotate(math.degrees(angle), resample=Image.BILINEAR, fillcolor=(120, 120, 120))

    def rot(x, y):
        x, y = x + pad - cx, y + pad - cy
        return (cx + x * math.cos(angle) + y * math.sin(angle), cy - x * math.sin(angle) + y * math.cos(angle))
    out["photo"] = (photo, rot)
    return out


def cmd_variants(args):
    """Mỗi trang của tệp nhãn (gold.jsonl hay pages.jsonl) thành bốn dạng ảnh không có lớp text, ghi variants.jsonl."""
    rows = [json.loads(l) for l in args.labels.read_text(encoding="utf-8").splitlines() if l.strip()]
    (args.out / "var").mkdir(parents=True, exist_ok=True)
    out = []
    for n, row in enumerate(rows):
        image = Image.open(args.labels.parent / row["image"]).convert("RGB")
        for name, (img, fn) in make_variants(image, n).items():
            path = f"var/{Path(row['image']).stem}-{name}.png"
            img.save(args.out / path)
            out.append({**row, "image": path, "variant": name, "text": False, "lines": [], "size": list(img.size),
                        "source_image": str(args.labels.parent / row["image"]),
                        "boxes": [{**b, "box": transform(b["box"], fn)} for b in row["boxes"]]})
    (args.out / "variants.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out),
                                             encoding="utf-8")
    print(len(out), "ảnh từ", len(rows), "trang")


def cmd_predict(args):
    """Chạy model nhìn ảnh của trat-sign-layout trên mọi ảnh của tệp nhãn như provider làm với trang không có lớp text,
    ghi dự đoán theo dạng --pred của scripts.bench_signzone (khung pixel trên ảnh của tệp nhãn)."""
    from trat.signlayout import THRESHOLD
    from trat.signnet import SignNet, predict
    import torch
    ck = torch.load(args.model, map_location="cpu", weights_only=False)
    net = SignNet(dim=ck["dim"], layers=ck["layers"], levels=ck["levels"], size=tuple(ck["size"]))
    net.load_state_dict(ck["state"])
    rows = [json.loads(l) for l in args.labels.read_text(encoding="utf-8").splitlines() if l.strip()]
    with open(args.out, "w", encoding="utf-8") as f:
        for row in rows:
            image = Image.open(args.labels.parent / row["image"]).convert("RGB")
            boxes = predict(net, image, threshold=min(THRESHOLD, args.threshold))
            f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")
    print("đã đoán", len(rows), "ảnh")


def anchored_sign(pieces, anchor: str, width: float, height: float) -> list[float]:
    """Vùng ký đặt tay: ngay dưới mẩu chữ có anchor (chức danh hay lời dặn ký), tính cả lời dặn ngay dưới nó, rộng 60 mm,
    cao tới 25 mm nhưng không chạm dòng chữ kế tiếp phía dưới."""
    fold = lambda t: re.sub(r"\s+([,.;:)])", r"\1", re.sub(r"\s+", " ", unicodedata.normalize("NFC", t)))
    hits = []
    for row in rows_of(pieces):  # mốc có thể nằm vắt qua nhiều mẩu, nên khớp trên cả hàng rồi lấy các mẩu chứa nó
        text, spans = "", []
        for q in row:  # gấp từng mẩu trước khi ghép, để vị trí ký tự của mỗi mẩu khớp với chuỗi đã gấp
            start = len(text) + (1 if text else 0)
            text = f"{text} {fold(q.text).strip()}" if text else fold(q.text).strip()
            spans.append((start, len(text), q))
        text = fold(text)
        key = fold(anchor)
        at = text.find(key)
        if at >= 0:
            part = [q for a, b, q in spans if b > at and a < at + len(key)]
            hits.append([min(q.box[0] for q in part), min(q.box[1] for q in part),
                         max(q.box[2] for q in part), max(q.box[3] for q in part)])
    if not hits:
        raise SystemExit(f"không thấy mốc {anchor!r}")
    box = max(hits, key=lambda b: b[1])
    cx, bottom = (box[0] + box[2]) / 2, box[3]
    for o in pieces:
        if (re.search(r"\((Ký|ký|Chữ ký|chữ ký)", o.text) and 0 <= o.box[1] - bottom < 8 * MM
                and o.box[0] - 5 <= cx <= o.box[2] + 5):
            bottom = max(bottom, o.box[3])
    below = [o.box[1] for o in pieces if o.box[1] > bottom + 1 and o.box[0] - 5 <= cx <= o.box[2] + 5]
    limit = min(below) - 1 * MM if below else bottom + 28 * MM
    w, h = 60 * MM, min(25 * MM, max(12 * MM, limit - bottom - 2 * MM))
    x = min(max(cx - w / 2, 0), width - w)
    return [round(x, 1), round(bottom + 1.5 * MM, 1), round(x + w, 1), round(bottom + 1.5 * MM + h, 1)]


def cmd_apply(args):
    """Áp review.json (sửa tay sau khi soát bằng mắt) lên pages.jsonl, ghi gold.jsonl. Mỗi khoá "<docid>-p<trang>":
    "drop": true bỏ trang; "sign_anchor": chuỗi của dòng mốc để đặt lại vùng ký và con dấu; "remove": danh sách loại khung
    bỏ đi; "note": ghi chú lý do."""
    review = json.loads((args.folder / "review.json").read_text(encoding="utf-8"))
    rows = [json.loads(l) for l in (args.folder / "pages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    out = []
    for row in rows:
        fix = review.get(f"{row['docid']}-p{row['page']}", {})
        if fix.get("drop"):
            continue
        if fix.get("sign_anchor"):
            pdf = pdf_text.open_pdf(args.docs / f"pdf/{row['docid']}.pdf")
            sign = anchored_sign(pdf_text.pieces(pdf[row["page"] - 1]), fix["sign_anchor"], *row["size"])
            pdf.close()
            row["boxes"] = [b for b in row["boxes"] if b["label"] not in ("sign", "seal")] + [
                {"label": "sign", "box": sign, "source": "review"},
                {"label": "seal", "box": [round(v, 1) for v in rule_seal(sign)], "source": "review"}]
        row["boxes"] = [b for b in row["boxes"] if b["label"] not in fix.get("remove", [])]
        # trang có chỗ ghi số hay ngày mà khung đề xuất không bắt được thì không chấm loại đó, khỏi tính khung đoán
        # đúng chỗ thành báo nhầm
        text = " ".join(l["text"] for l in row["lines"])
        have = {b["label"] for b in row["boxes"]}
        row["skip"] = sorted(set(row.get("skip", [])) | ({"number"} if "number" not in have and "Số" in text else set())
                             | ({"date"} if "date" not in have and "ngày" in text else set()) | set(fix.get("skip", [])))
        out.append(row)
    (args.folder / "gold.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out),
                                            encoding="utf-8")
    print(len(out), "trang vào gold.jsonl")


def cmd_sheet(args):
    rows = [json.loads(l) for l in (args.folder / "pages.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    args.out.mkdir(parents=True, exist_ok=True)
    for start in range(0, len(rows), args.per_sheet):
        tiles = []
        for k, row in enumerate(rows[start:start + args.per_sheet]):
            image = Image.open(args.folder / row["image"]).convert("RGB")
            pen = ImageDraw.Draw(image)
            for box in row["boxes"]:
                pen.rectangle(box["box"], outline=COLORS[box["label"]], width=4)
            pen.text((10, 10), f"#{start + k} {row['docid']} p{row['page']}", fill=(200, 0, 0))
            tiles.append(image.resize((image.width // 2, image.height // 2)))
        sheet = Image.new("RGB", (sum(t.width for t in tiles), max(t.height for t in tiles)), "white")
        x = 0
        for t in tiles:
            sheet.paste(t, (x, 0))
            x += t.width
        sheet.save(args.out / f"sheet-{start:03d}.png")
    print("đã vẽ", (len(rows) + args.per_sheet - 1) // args.per_sheet, "tờ")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["pick", "propose", "apply", "sheet", "variants", "predict"])
    p.add_argument("folder", type=Path, help="pick: datasets/docs; sheet: thư mục bộ test")
    p.add_argument("out", type=Path)
    p.add_argument("--per-doc", type=int, default=3)
    p.add_argument("--max", type=int, default=150, help="pick: số trang tối đa")
    p.add_argument("--exclude", type=Path, help="pick: JSON danh sách docid đã dùng để train model vị trí ký")
    p.add_argument("--per-sheet", type=int, default=4)
    p.add_argument("--seed", type=int, default=29)
    p.add_argument("--model", type=Path, default=Path("model/signzone/a-frozen-m1-resumed.pt"))
    p.add_argument("--threshold", type=float, default=0.5)
    args = p.parse_args()
    if args.cmd == "pick":
        args.docs = args.folder
        cmd_pick(args)
    elif args.cmd == "variants":
        args.labels, args.out = args.folder, args.out
        cmd_variants(args)
    elif args.cmd == "predict":
        args.labels = args.folder
        cmd_predict(args)
    elif args.cmd == "apply":
        args.docs = args.out
        cmd_apply(args)
    elif args.cmd == "propose":
        args.docs = args.out
        cmd_propose(args)
    else:
        cmd_sheet(args)


if __name__ == "__main__":
    main()
