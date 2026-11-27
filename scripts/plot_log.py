"""Vẽ đường loss và độ chính xác trên tập val từ nhật ký train của VietOCR, nhiều lần chạy chung một hình.

    python -m scripts.plot_log model/vietocr/*.log
    python -m scripts.plot_log model/train.log

Ghi ra out/train_curves.png.
"""
import re
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402


def read(path: Path):
    train, valid = [], []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        if m := re.search(r"iter: (\d+) - train loss: ([\d.]+)", line):
            train.append((int(m[1]), float(m[2])))
        if m := re.search(r"iter: (\d+) - valid loss: ([\d.]+) - acc full seq: ([\d.]+) - acc per char: ([\d.]+)", line):
            valid.append((int(m[1]), float(m[2]), float(m[3]), float(m[4])))
    return train, valid


def main() -> None:
    figure, (loss_axis, acc_axis) = plt.subplots(1, 2, figsize=(13, 4.5))
    for name in sys.argv[1:]:
        path = Path(name)
        train, valid = read(path)
        if not train:
            continue
        line, = loss_axis.plot(*zip(*train), label=f"{path.stem} train")
        if valid:
            loss_axis.plot([v[0] for v in valid], [v[1] for v in valid], "--", color=line.get_color(), label=f"{path.stem} val")
            acc_axis.plot([v[0] for v in valid], [v[2] for v in valid], color=line.get_color(), label=path.stem)
    loss_axis.set(title="loss (train liền, val đứt)", xlabel="vòng")
    acc_axis.set(title="tỉ lệ dòng đọc đúng hết trên tập val", xlabel="vòng")
    loss_axis.legend(fontsize=7)
    acc_axis.legend(fontsize=7)
    Path("out").mkdir(exist_ok=True)
    figure.tight_layout()
    figure.savefig("out/train_curves.png", dpi=110)
    print("xem out/train_curves.png")


if __name__ == "__main__":
    main()
