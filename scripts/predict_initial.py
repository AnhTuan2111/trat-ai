"""Đoán ký nháy theo dòng chữ (trat.initial, issue #30) trên các trang của một tệp nhãn, ghi dự đoán cho
scripts.bench_signzone.

    python -m scripts.predict_initial model/signzone/<tên>.pkl datasets/signzone/gold.jsonl <ra.jsonl> --docs datasets/docs
        [--base <dự đoán của model nhìn ảnh.jsonl>]

Trang có lớp text thì ký nháy lấy từ bộ chấm dòng; trang scan giữ ký nháy của --base. --base có thì các loại khung khác
lấy từ đó, để chấm cả bộ khung một lượt. Mọi khung ký nháy giữ score, ngưỡng của model ghi trong tệp .pkl đã áp sẵn.
"""
import argparse
import json
import pickle
from pathlib import Path

import numpy as np

from scripts.train_initial import decode, page_rows, read_meta


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--docs", type=Path, action="append", required=True)
    parser.add_argument("--base", type=Path)
    args = parser.parse_args()
    with open(args.model, "rb") as f:
        saved = pickle.load(f)
    meta, _ = read_meta(args.docs)
    base = {}
    if args.base:
        for line in args.base.read_text(encoding="utf-8").splitlines():
            if line.strip():
                row = json.loads(line)
                base[row["image"]] = row["boxes"]
    with open(args.out, "w", encoding="utf-8") as f:
        for line in args.labels.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            boxes = list(base.get(row["image"], []))
            if row["text"] and row.get("lines"):
                boxes = [b for b in boxes if b["label"] != "initial"]
                feats = page_rows(row, saved["issuers"], saved.get("kinds", {}), meta)
                if feats:
                    scores = saved["model"].predict_proba(np.array(feats))[:, 1]
                    boxes += decode(row, scores, saved["shape"], saved["threshold"])
            f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
