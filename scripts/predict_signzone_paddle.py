"""Chạy model PP-DocLayout-M đã fine-tune cho vùng ký (issue #29, model B) trên các trang của một tệp nhãn, ghi dự đoán
cho scripts.bench_signzone.

    python -m scripts.predict_signzone_paddle <thư mục model inference> datasets/signzone/gold.jsonl <ra.jsonl> [--device cpu]

Thư mục model là best_model/inference mà PaddleX xuất ra sau khi train trên dữ liệu của scripts.signzone_coco, nên tên
nhãn model trả về trùng trat.signzone.LABELS. Giữ mọi khung có score từ 0,05 trở lên để bench tự chọn ngưỡng. Ghi thêm
thời gian chạy trung vị mỗi trang.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import numpy as np
from PIL import Image

from trat.signzone import LABELS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    from paddleocr import LayoutDetection
    model = LayoutDetection(model_name="PP-DocLayout-M", model_dir=str(args.model), device=args.device, threshold=0.05)
    root = args.labels.parent
    rows = [json.loads(l) for l in args.labels.read_text(encoding="utf-8").splitlines() if l.strip()]
    seconds = []
    with open(args.out, "w", encoding="utf-8") as f:
        for row in rows:
            pixels = np.asarray(Image.open(root / row["image"]).convert("RGB"))[:, :, ::-1].copy()
            start = time.time()
            found = model.predict(pixels)[0]["boxes"]
            seconds.append(time.time() - start)
            boxes = [{"label": b["label"], "score": round(float(b["score"]), 3),
                      "box": [round(float(v), 1) for v in b["coordinate"]]} for b in found if b["label"] in LABELS]
            f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")
    print(f"{len(rows)} trang, mỗi trang {statistics.median(seconds) * 1000:.0f} ms trên {args.device} (trung vị)")


if __name__ == "__main__":
    main()
