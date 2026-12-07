"""Chạy model tìm vùng ký (trat.signnet) trên các trang của một tệp nhãn, ghi dự đoán cho scripts.bench_signzone.

    python -m scripts.predict_signzone model/signzone/<tên>.pt datasets/signzone/gold.jsonl <ra.jsonl> [--device cuda:0]

Mỗi dòng ra: {"image", "boxes": [{"label", "box", "score"}]}, khung pixel trên ảnh trang 150 dpi, giữ mọi khung có
score từ 0,05 trở lên để bench tự chọn ngưỡng. Ghi thêm thời gian chạy trung vị mỗi trang.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import torch
from PIL import Image

from trat.signnet import SignNet, predict


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--device", default="cpu")
    args = parser.parse_args()
    saved = torch.load(args.model, map_location="cpu", weights_only=True)
    model = SignNet(saved["dim"], saved["layers"], levels=saved.get("levels", 1),
                    size=tuple(saved.get("size", (640, 896))))
    model.load_state_dict(saved["state"])
    model.to(args.device).eval()
    root = args.labels.parent
    rows = [json.loads(l) for l in args.labels.read_text(encoding="utf-8").splitlines() if l.strip()]
    seconds = []
    with open(args.out, "w", encoding="utf-8") as f:
        for row in rows:
            image = Image.open(root / row["image"]).convert("RGB")
            start = time.time()
            boxes = predict(model, image, args.device, threshold=0.05)
            seconds.append(time.time() - start)
            f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")
    print(f"{len(rows)} trang, mỗi trang {statistics.median(seconds) * 1000:.0f} ms trên {args.device} (trung vị)")


if __name__ == "__main__":
    main()
