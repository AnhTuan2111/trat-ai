"""Chạy phần vùng ký của trat-sign-layout trên golden dataset theo đường đi của request thật (issue #31), ghi dự đoán cho
scripts.bench_signzone.

    python -m scripts.predict_sign_layout model/signzone/<m1>.pt model/signzone/<bộ chấm dòng>.pkl \\
        datasets/signzone/gold.jsonl <ra.jsonl>

Mỗi trang của gold dựng thành một request như hệ thống gửi: dòng chữ đổi sang phần trăm trang, ảnh trang thu về 100 dpi
và nén JPEG, rồi gọi trat.signlayout.zones. Khung trả về (phần trăm trang) đổi lại pixel ở pdf_text.DPI để chấm. Khung ký
nháy luôn có một khung trên trang có lớp text, nên chấm ký nháy trên các trang có ký nháy của gold; chấm bằng
--threshold 0 vì khung của model tìm vùng ký đã lọc theo ngưỡng trong trat.signlayout.
"""
import argparse
import json
import time
from pathlib import Path

from PIL import Image

from trat.signlayout import KINDS, ZoneModels, host_jpeg, zones

LABELS = {kind: label for label, kind in KINDS.items()}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("net", type=Path)
    parser.add_argument("scorer", type=Path)
    parser.add_argument("labels", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    models = ZoneModels()
    root = args.labels.parent
    seconds = []
    with open(args.out, "w", encoding="utf-8") as f:
        for line in args.labels.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            row = json.loads(line)
            width, height = row["size"]
            lines = [{"id": f"p1.l{k + 1}", "text": l["text"],
                      "box": [l["box"][0] * 100 / width, l["box"][1] * 100 / height, l["box"][2] * 100 / width,
                              l["box"][3] * 100 / height]}
                     for k, l in enumerate(row.get("lines") or [])] if row["text"] else []
            page = {"page": row["page"], "hasText": bool(row["text"]), "lines": lines}
            image = host_jpeg(Image.open(root / row["image"]))
            started = time.time()
            found, _ = zones(models, args.net, args.scorer, [page], [image], row["pages"])
            seconds.append(time.time() - started)
            boxes = [{"label": LABELS[z["kind"]], "score": z["confidence"],
                      "box": [z["box"][0] * width / 100, z["box"][1] * height / 100, z["box"][2] * width / 100,
                              z["box"][3] * height / 100]} for z in found]
            f.write(json.dumps({"image": row["image"], "boxes": boxes}, ensure_ascii=False) + "\n")
    seconds.sort()
    print(f"{len(seconds)} trang, trung vị {seconds[len(seconds) // 2]:.2f} giây mỗi trang trên CPU")


if __name__ == "__main__":
    main()
