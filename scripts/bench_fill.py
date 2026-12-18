"""Chấm chỗ ghi số, ngày của trat/fill.py (issue #52) trên golden dataset của trat-sign-layout.

Với mỗi văn bản có ô số hay ô ngày ở trang 1 trong đáp án (datasets/signlayout/gold.jsonl), chạy như trang Chạy thử: model
tìm vùng ký trên ảnh trang 1 (ảnh JPEG 100 dpi như hệ thống gửi), hàng chữ đọc từ lớp text kèm phông, bản scan và ảnh thì
OCR quanh ô (server/provider.scan_rows), rồi trat.fill.analyze. Một ô tính là trúng khi ô số (hay khung bao ô ngày và ô
tháng) chồng lên ô đáp án từ một nửa bề rộng ô đáp án trở lên và cùng hàng. Đếm theo loại tệp và theo nguồn
của ô: model tìm, dòng tìm được trong chữ của trang (model sót), hay vị trí mặc định (không tìm ra, người dùng phải kéo).
Chạy: python -m scripts.bench_fill [--model model/signzone/hand-v6-seal75.pt] [--out experiments/scores/fill_v1.json]
"""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from PIL import Image

from trat import ROOT, pdf_text
from trat import fill as filling
from trat.signlayout import ZoneModels, host_jpeg
from trat.signlayout import zones as find_zones
from trat.provenance import snapshot


def hit(box: list[float] | None, gold: list[float]) -> bool:
    if not box:
        return False
    width = min(box[2], gold[2]) - max(box[0], gold[0])
    height = min(box[3], gold[3]) - max(box[1], gold[1])
    return width >= 0.5 * (gold[2] - gold[0]) and height > 0


def value_box(slots: dict) -> list[float] | None:
    """Khung để so với đáp án: ô số; với dòng ngày là khung bao ô ngày và ô tháng, vì đáp án ô ngày phủ từ sau "ngày" tới
    trước "năm"."""
    if "NUMBER" in slots:
        return slots["NUMBER"]["box"]
    parts = [slots[k]["box"] for k in ("DAY", "MONTH") if k in slots]
    if not parts:
        return None
    return [min(p[0] for p in parts), min(p[1] for p in parts), max(p[2] for p in parts), max(p[3] for p in parts)]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--gold", default=str(ROOT / "datasets" / "signlayout" / "gold.jsonl"))
    # mặc định là zones.pt của trat-sign-layout v6
    parser.add_argument("--model", default=str(ROOT / "model" / "signzone" / "hand-v6-seal75.pt"))
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    import server.provider as provider
    from server.engine import Engine
    provider.engine = Engine()
    models = ZoneModels()
    gold_path = Path(args.gold)
    table: dict = defaultdict(lambda: defaultdict(int))
    rows_out = []
    for line in gold_path.read_text(encoding="utf-8").splitlines():
        item = json.loads(line)
        # trang có thể có hai dòng ngày (phần đầu và cạnh chữ ký): trúng một trong các ô đáp án cùng loại là trúng
        answers: dict[str, list] = defaultdict(list)
        for a in item["answers"].get("1", []):
            if a["label"] in ("number", "date"):
                answers[a["label"]].append(a["box"])
        if not answers:
            continue
        path = gold_path.parent / item["file"]
        has_text = False
        if item["kind"] == "pdf":
            pdf = pdf_text.open_pdf(path)
            page = pdf[0]
            image = pdf_text.render(page)
            has_text = filling.has_text_layer(page)
            if has_text:
                rows = filling.text_rows(pdf_text.pieces(page), *image.size, filling.char_fonts(page, *image.size))
        else:
            image = Image.open(path).convert("RGB")
        zones, _ = find_zones(models, Path(args.model), None, [{"page": 1, "hasText": has_text, "lines": []}],
                              [host_jpeg(image)], item.get("pages", 1))
        if not has_text:
            rows, zones = provider.scan_rows(image, zones, 1)
        if item["kind"] == "pdf":
            pdf.close()
        found = filling.analyze(zones, rows, 1, {})
        record = {"id": item["id"], "group": item["group"]}
        for label, golds in answers.items():
            got = found[label]
            box = value_box(got["slots"])
            ok = got["source"] != "default" and any(hit(box, gold) for gold in golds)
            gold = golds
            key = (item["group"], label)
            table[key]["total"] += 1
            table[key][got["source"]] += 1
            table[key]["hit"] += ok
            record[label] = {"source": got["source"], "hit": ok, "box": box, "gold": gold,
                             "slots": {k: [v["box"], v["current"], v["filled"]] for k, v in got["slots"].items()},
                             "hints": [h["text"] for h in got["hints"]]}
        rows_out.append(record)
        print(item["id"], {k: (v["source"], v["hit"]) for k, v in record.items() if isinstance(v, dict)}, flush=True)
    summary = {}
    for (group, label), counts in sorted(table.items()):
        summary[f"{group} {label}"] = dict(counts)
        print(f"{group:12} {label:6} trúng {counts['hit']}/{counts['total']}  model {counts['model']}  "
              f"dòng chữ {counts['text']}  mặc định {counts['default']}")
    for label in ("number", "date"):
        total = sum(c["total"] for (g, l), c in table.items() if l == label)
        good = sum(c["hit"] for (g, l), c in table.items() if l == label)
        print(f"tổng {label}: {good}/{total}")
    if args.out:
        Path(args.out).write_text(json.dumps({"model": args.model, "summary": summary, "items": rows_out, "env": snapshot()},
                                             ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
