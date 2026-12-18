"""Chấm từng chỗ trống ngày, tháng, năm, địa danh, ký hiệu (issue #54) trên golden dataset của trat-sign-layout.

Đáp án ở datasets/signlayout/slots.jsonl: 91 trang có dòng số hay dòng ngày, khoanh tay bằng mắt (quy ước khung ghi ở
README của thư mục đó). Chấm hai tầng, đều theo loại tệp:

- model: khung model tìm vùng ký đoán (ngưỡng từng loại ghi trong model) trên ảnh JPEG 100 dpi như hệ thống gửi. Trúng
  khi tâm khung đoán nằm trong khung đáp án nới 0,5% trang; khung đoán không trúng đáp án nào là báo nhầm.
- ghi: chạy như trang Chạy thử (model, hàng chữ từ lớp text hay OCR quanh ô, trat.fill.analyze), lấy ô DAY, MONTH,
  YEAR, PLACE của dòng ngày rồi so với đáp án cùng cách. Tầng này cho thấy chữ ghi vào có đúng chỗ trống không, kể cả
  khi model cũ chưa có loại khung chỗ trống (ô lúc đó ước theo chữ OCR đọc ra).

Chạy: python -m scripts.bench_slots --model <zones.pt> [--out experiments/scores/<tên>.json]
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from PIL import Image

from trat import ROOT, pdf_text
from trat import fill as filling
from trat.signlayout import SLOT_KINDS, ZoneModels, host_jpeg
from trat.signlayout import zones as find_zones
from trat.signnet import load, predict
from trat.provenance import snapshot

MARGIN = 0.5  # phần trăm trang
FILL_KEYS = {"DAY": "day", "MONTH": "month", "YEAR": "year", "PLACE": "place"}


def inside(box: list[float], gold: list[float], align: str = "center") -> bool:
    """Điểm chữ bám vào có nằm trong khung đáp án không. Ô căn giữa (ngày, tháng) lấy tâm khung; ô căn trái (năm) lấy mép
    trái vì chữ viết từ đó, ô căn phải (địa danh) lấy mép phải. Ô địa danh, ô năm được khoanh rộng ra phần giấy trắng để
    chữ dài có chỗ tràn, nên lấy tâm thì một ô đặt chữ đúng chỗ vẫn bị tính là trượt."""
    cx = {"left": box[0], "right": box[2]}.get(align, (box[0] + box[2]) / 2)
    cy = (box[1] + box[3]) / 2
    return gold[0] - MARGIN <= cx <= gold[2] + MARGIN and gold[1] - MARGIN <= cy <= gold[3] + MARGIN


def page_of(gold_dir: Path, items: dict, entry: dict) -> tuple[Image.Image, bool, list]:
    """Ảnh trang của mục golden, có lớp text không, và hàng chữ lớp text (nếu có)."""
    item = items[entry["id"]]
    path = gold_dir / item["file"]
    if item["kind"] != "pdf":
        return Image.open(path).convert("RGB"), False, []
    pdf = pdf_text.open_pdf(path)
    page = pdf[entry["page"] - 1]
    image = pdf_text.render(page)
    rows = []
    has_text = filling.has_text_layer(page)
    if has_text:
        rows = filling.text_rows(pdf_text.pieces(page), *image.size, filling.char_fonts(page, *image.size))
    pdf.close()
    return image, has_text, rows


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "datasets" / "signlayout"))
    # mặc định là zones.pt của trat-sign-layout v6
    parser.add_argument("--model", default=str(ROOT / "model" / "signzone" / "hand-v6-seal75.pt"))
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    import server.provider as provider
    from server.engine import Engine
    provider.engine = Engine()
    gold_dir = Path(args.gold)
    items = {json.loads(l)["id"]: json.loads(l) for l in (gold_dir / "gold.jsonl").read_text(encoding="utf-8").splitlines()}
    entries = [json.loads(l) for l in (gold_dir / "slots.jsonl").read_text(encoding="utf-8").splitlines()]
    net = load(args.model)
    models = ZoneModels()
    table: dict = defaultdict(lambda: defaultdict(int))
    records = []
    for entry in entries:
        image, has_text, rows = page_of(gold_dir, items, entry)
        group = entry["group"]
        jpeg = host_jpeg(image)
        golds = defaultdict(list)
        for a in entry["answers"]:
            golds[a["label"]].append(a["box"])
        # tầng model
        width, height = jpeg.size
        found = defaultdict(list)
        for b in predict(net, jpeg, threshold=None):
            if b["label"] in SLOT_KINDS:
                x0, y0, x1, y1 = b["box"]
                found[b["label"]].append([x0 * 100 / width, y0 * 100 / height, x1 * 100 / width, y1 * 100 / height])
        record = {"id": entry["id"], "page": entry["page"], "group": group, "model": {}, "fill": {}}
        for label in SLOT_KINDS:
            want, have = golds.get(label, []), found.get(label, [])
            ok = sum(any(inside(h, g) for h in have) for g in want)
            false = sum(not any(inside(h, g) for g in want) for h in have)
            t = table[("model", group, label)]
            t["hit"] += ok
            t["total"] += len(want)
            t["false"] += false
            record["model"][label] = {"hit": ok, "total": len(want), "false": false}
        # tầng ghi
        zones, _ = find_zones(models, Path(args.model), None, [{"page": 1, "hasText": has_text, "lines": []}], [jpeg], 1)
        page_rows = rows
        if not has_text:
            page_rows, zones = provider.scan_rows(image, zones, 1)
        out = filling.analyze(zones, page_rows, 1, {}, None if has_text else image)
        slots = out["date"]["slots"]
        for key, label in FILL_KEYS.items():
            want = golds.get(label, [])
            if not want:
                continue
            box = slots.get(key, {}).get("box")
            align = filling.SLOT_ALIGN.get(key, "center")
            ok = bool(box) and any(inside(box, g, align) for g in want)
            t = table[("fill", group, label)]
            t["hit"] += ok
            t["total"] += 1
            record["fill"][label] = {"hit": ok, "box": box, "gold": want}
        records.append(record)
        print(entry["id"], entry["page"], {k: v["hit"] for k, v in record["fill"].items()}, flush=True)
    summary = {}
    for (layer, group, label), c in sorted(table.items()):
        summary[f"{layer} {group} {label}"] = dict(c)
    for layer in ("model", "fill"):
        for label in SLOT_KINDS:
            rows_ = [(g, c) for (l, g, lab), c in table.items() if l == layer and lab == label and c["total"]]
            if not rows_:
                continue
            hit, total = sum(c["hit"] for _, c in rows_), sum(c["total"] for _, c in rows_)
            false = sum(c.get("false", 0) for _, c in rows_)
            scan = [(g, c) for g, c in rows_ if not g.startswith("pdf-text") and g != "pdf-form"]
            print(f"{layer:5} {label:6} trúng {hit}/{total}" + (f", nhầm {false}" if layer == "model" else "")
                  + f"; scan, ảnh {sum(c['hit'] for _, c in scan)}/{sum(c['total'] for _, c in scan)}")
    if args.out:
        Path(args.out).write_text(json.dumps({"model": args.model, "summary": summary, "items": records, "env": snapshot()},
                                             ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
