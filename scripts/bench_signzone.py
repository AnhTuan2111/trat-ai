"""Chấm vùng ký số, con dấu, ô số, ô ngày, ký nháy trên golden dataset (issue #29).

    python -m scripts.bench_signzone datasets/docs datasets/signzone/gold.jsonl --rule --out experiments/scores/signzone_rule.json
    python -m scripts.bench_signzone datasets/docs datasets/signzone/gold.jsonl --pred <dự đoán.jsonl> --out ...

Đáp án là các trang đã soát bằng mắt trong gold.jsonl (dạng của scripts.sign_labels, thêm "skip": các loại khung không
chấm trên trang đó vì soát thấy nhãn thiếu hay không chắc). --rule chấm luật làm mốc:
- chữ ký: luật đặt vùng ký của hệ thống quản lý văn bản (trat.signzone.rule_sign_zone), họ tên người ký lấy từ cổng
  (--no-name: không biết họ tên, luật phải dựa vào khối chức vụ);
- con dấu: trùm một phần ba bên trái ô ký theo Nghị định 30 (rule_seal);
  hai luật trên chỉ chạy trên trang có chữ ký, như hệ thống chỉ đặt vùng ký trên trang ký;
- ô số, ô ngày: luật tìm chỗ điền của Trát (trat.layout_rules.find_fields) trên lớp text, bản scan thì không có;
- ký nháy: sau dấu "./." như luật của hệ thống (rule_initial).
--pred là tệp jsonl, mỗi dòng {"image", "boxes": [{"label", "box", "score"}]}, khung pixel ở 150 dpi như gold.

Một khung đáp án tính là trúng khi tâm khung đoán nằm trong khung đáp án nới rộng thêm MARGIN mm. Khung đoán không trúng khung
đáp án nào cùng loại thì tính là báo nhầm. Ghi thêm trung vị khoảng cách tâm (mm) và IoU của khung trúng. Mỗi điểm báo riêng
cho trang có lớp text và bản scan.
"""
import argparse
import json
import statistics
from pathlib import Path

from trat import pdf_text
from trat.layout_rules import find_fields
from trat.signzone import LABELS, MM, iou, rule_initial, rule_seal, rule_sign_zone
from trat.provenance import snapshot

MARGIN = {"sign": 5, "seal": 5, "number": 3, "date": 3, "initial": 5, "ref": 3, "seam": 5, "mark": 5, "day": 2,
          "month": 2, "year": 2, "place": 2, "symbol": 2}


def center(box):
    return (box[0] + box[2]) / 2, (box[1] + box[3]) / 2


def inside(point, box, margin):
    return box[0] - margin <= point[0] <= box[2] + margin and box[1] - margin <= point[1] <= box[3] + margin


def rule_predict(folder: Path, row: dict, signer: str) -> list[dict]:
    width, height = row["size"]
    labels = {b["label"] for b in row["boxes"]}
    out = []
    # hệ thống chỉ đặt vùng ký trên trang ký; dấu treo trên trang phụ lục thì luật không có cách đặt
    if "sign" in labels:
        sign = rule_sign_zone(row["lines"], [signer] if signer else [], width, height)
        if sign:
            out.append({"label": "sign", "box": sign, "score": 1.0})
            out.append({"label": "seal", "box": rule_seal(sign), "score": 1.0})
    if "initial" in labels:
        box = rule_initial(row["lines"], width)
        if box:
            out.append({"label": "initial", "box": box, "score": 1.0})
    if labels & {"number", "date"} and row["text"]:
        pdf = pdf_text.open_pdf(folder / "pdf" / f"{row['docid']}.pdf")
        fields = find_fields(pdf_text.pieces(pdf[row["page"] - 1]), width, height)
        pdf.close()
        if fields["number"]:
            x, _ = fields["number"]["point"]
            box = fields["number"]["box"]
            out.append({"label": "number", "box": [x, box[1], x + 12 * MM, box[3]], "score": 1.0})
        if fields["date"]:
            x, _ = fields["date"]["point"]
            month = fields["date"]["month_point"][0]
            box = fields["date"]["box"]
            out.append({"label": "date", "box": [x, box[1], month + 8 * MM, box[3]], "score": 1.0})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("gold", type=Path)
    parser.add_argument("--rule", action="store_true")
    parser.add_argument("--no-name", action="store_true", help="luật mốc không được biết họ tên người ký")
    parser.add_argument("--pred", type=Path)
    parser.add_argument("--threshold", type=float, default=0.5, help="bỏ khung đoán có score thấp hơn")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.rule == bool(args.pred):
        raise SystemExit("chọn một trong --rule, --pred")
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    gold = [json.loads(l) for l in args.gold.read_text(encoding="utf-8").splitlines() if l.strip()]
    preds = {}
    if args.pred:
        for line in args.pred.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                preds[row["image"]] = [b for b in row["boxes"] if b.get("score", 1) >= args.threshold]
    stats = {}
    wrong = []
    for row in gold:
        kind = "text" if row["text"] else "scan"
        signer = "" if args.no_name else meta.get(row["docid"], {}).get("signer", "")
        got = rule_predict(args.folder, row, signer) if args.rule else preds.get(row["image"], [])
        for label in LABELS:
            if label in row.get("skip", []):  # nhãn soát thấy không chắc trên trang này thì không chấm
                continue
            want = [b["box"] for b in row["boxes"] if b["label"] == label]
            have = [b["box"] for b in got if b["label"] == label]
            if not want and not have:
                continue
            s = stats.setdefault(label, {}).setdefault(kind, {"hit": 0, "total": 0, "false": 0, "dist": [], "iou": []})
            margin = MARGIN[label] * MM
            for box in want:
                s["total"] += 1
                hits = [h for h in have if inside(center(h), box, margin)]
                if hits:
                    best = max(hits, key=lambda h: iou(h, box))
                    s["hit"] += 1
                    (cx, cy), (gx, gy) = center(best), center(box)
                    s["dist"].append(((cx - gx) ** 2 + (cy - gy) ** 2) ** 0.5 / MM)
                    s["iou"].append(iou(best, box))
                else:
                    wrong.append({"image": row["image"], "label": label, "want": box, "got": have})
            s["false"] += sum(not any(inside(center(h), box, MM * MARGIN[label]) for box in want) for h in have)
    report = {}
    for label in LABELS:
        for kind, s in sorted(stats.get(label, {}).items()):
            report[f"{label}/{kind}"] = {
                "hit": s["hit"], "total": s["total"], "false": s["false"],
                "median_mm": round(statistics.median(s["dist"]), 1) if s["dist"] else None,
                "median_iou": round(statistics.median(s["iou"]), 2) if s["iou"] else None}
            r = report[f"{label}/{kind}"]
            print(f"{label:<8}{kind:<5} trúng {r['hit']}/{r['total']}, báo nhầm {r['false']}, lệch tâm {r['median_mm']} mm, "
                  f"IoU {r['median_iou']}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({"gold": str(args.gold), "pages": len(gold), "scores": report, "wrong": wrong[:80], "env": snapshot()},
                                   ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
