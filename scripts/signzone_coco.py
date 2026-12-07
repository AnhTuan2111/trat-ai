"""Chuyển nhãn vùng ký (scripts.sign_labels, scripts.sign_negatives) sang dạng COCO để fine-tune PP-DocLayout-M bằng
PaddleX (issue #29, model B).

    python -m scripts.signzone_coco datasets/signzone <thư mục ra>

Thư mục ra theo cách PaddleX đọc dataset phát hiện đối tượng: images/ chứa ảnh trang (hard link tới ảnh của datasets/signzone,
không chép), annotations/instance_train.json và instance_val.json. Mỗi loại khung của trat.signzone.LABELS là một category,
id tính từ 1. Trang không có khung vẫn ghi vào để model học cả lúc không có gì; trang có skip thì bỏ. Tập test không ghi ra,
vì chấm bằng scripts.bench_signzone trên gold.jsonl.
"""
import argparse
import json
import os
import shutil
from pathlib import Path

from trat.signzone import LABELS


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    (args.out / "images").mkdir(parents=True)
    (args.out / "annotations").mkdir()
    rows = []
    for name in ("labels.jsonl", "negatives.jsonl"):
        path = args.data / name
        if path.exists():
            rows += [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]
    categories = [{"id": i + 1, "name": label, "supercategory": "sign"} for i, label in enumerate(LABELS)]
    for split in ("train", "val"):
        images, annotations = [], []
        for row in rows:
            if row["split"] != split or row.get("skip"):
                continue
            name = Path(row["image"]).name
            target = args.out / "images" / name
            if not target.exists():
                try:
                    os.link(args.data / row["image"], target)
                except OSError:
                    shutil.copy2(args.data / row["image"], target)
            image_id = len(images) + 1
            images.append({"id": image_id, "file_name": name, "width": row["size"][0], "height": row["size"][1]})
            for box in row["boxes"]:
                x0, y0, x1, y1 = box["box"]
                annotations.append({"id": len(annotations) + 1, "image_id": image_id,
                                    "category_id": LABELS.index(box["label"]) + 1, "bbox": [x0, y0, x1 - x0, y1 - y0],
                                    "area": (x1 - x0) * (y1 - y0), "iscrowd": 0})
        (args.out / "annotations" / f"instance_{split}.json").write_text(
            json.dumps({"images": images, "annotations": annotations, "categories": categories}), encoding="utf-8")
        print(f"{split}: {len(images)} ảnh, {len(annotations)} khung")


if __name__ == "__main__":
    main()
