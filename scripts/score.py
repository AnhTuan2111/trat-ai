"""Chấm model trên một tệp label, mỗi dòng là <ảnh><tab><chữ người gắn>.

    python -m scripts.score data/test.txt
    python -m scripts.score data/test.txt --weights model/vietocr/mix1500lr3.pth
"""
import argparse
import time
from pathlib import Path

from PIL import Image

from trat.recognizer import load_recognizer


def edit_distance(a: str, b: str) -> int:
    """Số chữ phải thêm, bớt hay đổi để a thành b."""
    row = list(range(len(b) + 1))
    for i, char_a in enumerate(a, start=1):
        previous, row[0] = row[0], i
        for j, char_b in enumerate(b, start=1):
            previous, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, previous + (char_a != char_b))
    return row[-1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("labels", type=Path)
    parser.add_argument("--config", default="vgg_seq2seq")
    parser.add_argument("--weights", help="tệp .pth đã fine-tune; bỏ trống thì dùng model gốc")
    parser.add_argument("--root", type=Path, help="thư mục gốc của đường dẫn ảnh; bỏ trống thì là thư mục chứa tệp label")
    parser.add_argument("--quiet", action="store_true", help="chỉ in dòng tổng kết")
    parser.add_argument("--device", default="cpu", help="cuda:0 để chấm nhanh trên GPU; thời gian mỗi dòng khi đó không phải của CPU")
    parser.add_argument("--batch", type=int, default=1, help="số dòng đọc một lượt; từ 2 trở lên thì nhanh hơn nhiều trên GPU")
    args = parser.parse_args()
    root = args.root or args.labels.parent

    recognizer = load_recognizer(args.config, args.weights, device=args.device)
    wrong_chars = total_chars = wrong_lines = count = 0
    start = time.time()
    rows = [line.split("\t", 1) for line in args.labels.read_text(encoding="utf-8").splitlines() if line.strip()]
    for first in range(0, len(rows), args.batch):
        part = rows[first:first + args.batch]
        images = [Image.open(root / name).convert("RGB") for name, _ in part]
        texts = [recognizer.predict(images[0])] if args.batch == 1 else recognizer.predict_batch(images)
        for (name, truth), predicted in zip(part, texts):
            distance = edit_distance(predicted, truth)
            wrong_chars, total_chars, count = wrong_chars + distance, total_chars + len(truth), count + 1
            if distance:
                wrong_lines += 1
                if not args.quiet:
                    print(f"{name}\n    label: {truth}\n    model: {predicted}")
    seconds = time.time() - start
    print(f"\nCER {wrong_chars / total_chars:.2%} ({wrong_chars}/{total_chars} chữ), "
          f"sai {wrong_lines}/{count} dòng, {seconds / count * 1000:.0f} ms mỗi dòng trên {args.device.upper()}")


if __name__ == "__main__":
    main()
