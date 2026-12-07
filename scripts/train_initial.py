"""Train bộ phân loại dòng mang ký nháy (trat.initial, issue #30) trên nhãn vùng ký của #29.

    python -m scripts.train_initial <thư mục nhãn> model/signzone/<tên>.pkl [--docs datasets/docs --docs C:/trat-data/add-A ...]

<thư mục nhãn> có labels.jsonl và negatives.jsonl như scripts.train_signzone đọc (đường dẫn ảnh tuyệt đối được). Chỉ lấy trang có
lớp text. negatives.jsonl không ghi dòng chữ nên đọc lại từ PDF: tìm <docs>/pdf/<docid>.pdf trong các thư mục --docs, các
thư mục này cũng cho meta.jsonl để biết cơ quan ban hành và loại văn bản. Ngưỡng chọn bằng chấm chéo 5 phần theo văn bản
trên tập train (trúng trừ báo nhầm lớn nhất, chấm như scripts.bench_signzone: tâm khung đoán nằm trong khung đáp án nới 5 mm),
tập val chỉ để xem lại. Ghi model bằng pickle cùng tệp .json bên cạnh.

--no-meta bỏ hai đặc trưng cơ quan ban hành và loại văn bản (luôn mang mã 0), cho provider: request của hệ thống quản lý
văn bản không có hai thông tin này (issue #31).
"""
import argparse
import json
import pickle
import statistics
from collections import Counter
from pathlib import Path

import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.model_selection import GroupKFold

from scripts.sign_labels import page_lines
from trat import pdf_text
from trat.initial import FEATURES, ISSUER, KIND, clean, line_features, match, place
from trat.signzone import MM

MARGIN = 5 * MM
MAX_PER_PAGE = 3


def read_meta(folders: list[Path]) -> tuple[dict, dict]:
    meta, pdfs = {}, {}
    for folder in folders:
        for line in (folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                meta.setdefault(row["docid"], row)
                path = folder / "pdf" / f"{row['docid']}.pdf"
                if row["docid"] not in pdfs and path.exists():
                    pdfs[row["docid"]] = path
    return meta, pdfs


def issuer_codes(rows: list[dict], meta: dict, key: str = "issuer", top: int = 120) -> dict:
    """Mã cho các cơ quan ban hành (key="issuer") hay loại văn bản (key="type") có nhiều trang train nhất; còn lại mang mã 0."""
    counts = Counter(meta.get(r["docid"], {}).get(key, "") for r in rows if r["split"] == "train")
    counts.pop("", None)
    return {name: code for code, (name, _) in enumerate(counts.most_common(top), start=1)}


def page_rows(row: dict, codes: dict, kinds: dict, meta: dict) -> list[list[float]]:
    width, height = row["size"]
    info = meta.get(row["docid"], {})
    return line_features(row["lines"], width, height, row["page"], row["pages"], codes.get(info.get("issuer", ""), 0),
                         kinds.get(info.get("type", ""), 0))


def decode(row: dict, scores, shape: dict, threshold: float) -> list[dict]:
    """Khung ký nháy cho một trang từ điểm từng dòng: tối đa MAX_PER_PAGE dòng có điểm từ ngưỡng trở lên."""
    lines = clean(row["lines"])
    order = [i for i in np.argsort(-scores) if scores[i] >= threshold][:MAX_PER_PAGE]
    return [{"label": "initial", "box": place(lines[i], shape, row["size"][0]), "score": round(float(scores[i]), 3)}
            for i in order]


def count(rows: list[dict], boxes: list[list[dict]]) -> tuple[int, int, int]:
    """(trúng, tổng, báo nhầm) như scripts.bench_signzone chấm ký nháy."""
    hit = total = false = 0
    for row, got in zip(rows, boxes):
        want = [b["box"] for b in row["boxes"] if b["label"] == "initial"]
        centers = [((b["box"][0] + b["box"][2]) / 2, (b["box"][1] + b["box"][3]) / 2) for b in got]
        inside = lambda c, w: w[0] - MARGIN <= c[0] <= w[2] + MARGIN and w[1] - MARGIN <= c[1] <= w[3] + MARGIN
        total += len(want)
        hit += sum(any(inside(c, w) for c in centers) for w in want)
        false += sum(not any(inside(c, w) for w in want) for c in centers)
    return hit, total, false


def classifier() -> HistGradientBoostingClassifier:
    return HistGradientBoostingClassifier(max_iter=400, learning_rate=0.05, max_leaf_nodes=31, l2_regularization=1.0,
                                          categorical_features=[ISSUER, KIND], random_state=30)


def split_pages(groups: list, scores, shape: dict, threshold: float) -> tuple[list[dict], list[list[dict]]]:
    """Chia điểm của mọi dòng về từng trang rồi đặt khung: trả (các trang, khung đoán của từng trang) cho count."""
    rows, boxes, start = [], [], 0
    for row, n in groups:
        rows.append(row)
        boxes.append(decode(row, scores[start:start + n], shape, threshold))
        start += n
    return rows, boxes


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--docs", type=Path, action="append", required=True)
    parser.add_argument("--no-meta", action="store_true", help="bỏ đặc trưng cơ quan ban hành và loại văn bản")
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    meta, pdfs = read_meta(args.docs)
    rows = [json.loads(l) for l in (args.data / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    rows = [r for r in rows if r["text"] and r.get("lines") and r["split"] in ("train", "val")]
    for line in (args.data / "negatives.jsonl").read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        if row["split"] not in ("train", "val") or row["docid"] not in pdfs:
            continue
        pdf = pdf_text.open_pdf(pdfs[row["docid"]])
        row["lines"] = page_lines(pdf[row["page"] - 1])
        pdf.close()
        if row["lines"]:
            row["text"] = True
            rows.append(row)
    codes = {} if args.no_meta else issuer_codes(rows, meta)
    kinds = {} if args.no_meta else issuer_codes(rows, meta, "type", 40)

    # nhãn dòng và độ lệch của khung so với đầu phải, giữa dòng
    xs, ys, groups, offsets = {"train": [], "val": []}, {"train": [], "val": []}, {"train": [], "val": []}, []
    matched = unmatched = 0
    for row in rows:
        feats = page_rows(row, codes, kinds, meta)
        if not feats:
            continue
        lines = clean(row["lines"])
        target = [0] * len(lines)
        for box in (b["box"] for b in row["boxes"] if b["label"] == "initial"):
            i = match(row["lines"], box)
            if i is None:
                unmatched += 1
                continue
            matched += 1
            target[i] = 1
            if row["split"] == "train":
                x0, y0, x1, y1 = lines[i]["box"]
                offsets.append(((box[0] + box[2]) / 2 - x1, (box[1] + box[3]) / 2 - (y0 + y1) / 2,
                                box[2] - box[0], box[3] - box[1]))
        xs[row["split"]] += feats
        ys[row["split"]] += target
        groups[row["split"]].append((row, len(feats)))
    shape = {key: statistics.median(o[k] for o in offsets) for k, key in enumerate(("dx", "dy", "w", "h"))}
    print(f"trang train {len(groups['train'])}, val {len(groups['val'])}; dòng train {len(ys['train'])}, "
          f"dương {sum(ys['train'])}; ký nháy bám dòng {matched}, không bám {unmatched}; khung "
          + ", ".join(f"{k} {v / MM:.1f} mm" for k, v in shape.items()), flush=True)

    # ngưỡng chọn bằng chấm chéo 5 phần theo văn bản trên tập train, vì tập val chỉ có chừng 60 ký nháy nên điểm dao động
    x, y = np.array(xs["train"]), np.array(ys["train"])
    docs = np.array([row["docid"] for row, n in groups["train"] for _ in range(n)])
    oof = np.zeros(len(y))
    for fit, held in GroupKFold(5).split(x, y, docs):
        oof[held] = classifier().fit(x[fit], y[fit]).predict_proba(x[held])[:, 1]
    best = None
    for threshold in np.arange(0.1, 0.91, 0.05):
        hit, total, false = count(*split_pages(groups["train"], oof, shape, threshold))
        print(f"ngưỡng {threshold:.2f}: chấm chéo trên train trúng {hit}/{total}, báo nhầm {false}", flush=True)
        if best is None or hit - false > best[1] - best[3]:
            best = (round(float(threshold), 2), hit, total, false)
    model = classifier().fit(x, y)
    val = count(*split_pages(groups["val"], model.predict_proba(np.array(xs["val"]))[:, 1], shape, best[0]))
    print(f"chọn ngưỡng {best[0]}: chấm chéo trúng {best[1]}/{best[2]}, báo nhầm {best[3]}; val trúng {val[0]}/{val[1]}, "
          f"báo nhầm {val[2]}")

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "wb") as f:
        pickle.dump({"model": model, "issuers": codes, "kinds": kinds, "shape": shape, "threshold": best[0], "features": FEATURES}, f)
    args.out.with_suffix(args.out.suffix + ".json").write_text(json.dumps({
        "data": str(args.data), "meta": not args.no_meta, "train_pages": len(groups["train"]), "val_pages": len(groups["val"]),
        "train_lines": len(ys["train"]), "train_positive": sum(ys["train"]), "matched": matched, "unmatched": unmatched,
        "shape_mm": {k: round(v / MM, 2) for k, v in shape.items()}, "threshold": best[0],
        "cross_validation": {"hit": best[1], "total": best[2], "false": best[3]},
        "val": {"hit": val[0], "total": val[1], "false": val[2]}}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
