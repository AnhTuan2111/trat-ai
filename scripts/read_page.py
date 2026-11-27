"""Đọc một trang văn bản: PaddleOCR tìm box (detection), VietOCR đọc chữ trong từng box (recognition).

    python -m scripts.read_page pages/sample.jpg

Kết quả nằm ở out/<tên trang>-p<số trang>/:
    boxes.jpg    trang có vẽ box
    crops/       ảnh từng dòng
    labels.txt   mỗi dòng là <ảnh><tab><chữ model đọc được>
"""
import argparse
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from trat.recognizer import load_recognizer


def open_pages(path: Path) -> list[Image.Image]:
    if path.suffix.lower() != ".pdf":
        return [Image.open(path).convert("RGB")]
    import pypdfium2
    # 150 dpi: chữ cỡ 13 còn rõ, ảnh chưa quá to cho CPU
    return [page.render(scale=150 / 72).to_pil().convert("RGB") for page in pypdfium2.PdfDocument(str(path))]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("page", type=Path)
    parser.add_argument("--config", default="vgg_seq2seq")
    parser.add_argument("--weights", help="tệp .pth đã fine-tune; bỏ trống thì dùng model gốc")
    args = parser.parse_args()

    from paddleocr import TextDetection
    detector = TextDetection(model_name="PP-OCRv6_small_det", device="cpu")
    recognizer = load_recognizer(args.config, args.weights, device="cpu")

    for number, image in enumerate(open_pages(args.page), start=1):
        out = Path("out") / f"{args.page.stem}-p{number}"
        (out / "crops").mkdir(parents=True, exist_ok=True)

        start = time.time()
        # PaddleOCR nhận ảnh theo thứ tự màu BGR, PIL giữ RGB nên phải đảo
        polys = detector.predict(np.array(image)[:, :, ::-1].copy())[0]["dt_polys"]
        boxes = [(p[:, 0].min(), p[:, 1].min(), p[:, 0].max(), p[:, 1].max()) for p in polys]
        boxes = sorted((tuple(int(v) for v in box) for box in boxes), key=lambda box: (box[1], box[0]))
        detect_seconds = time.time() - start

        start = time.time()
        lines, drawing = [], image.copy()
        pen = ImageDraw.Draw(drawing)
        for index, box in enumerate(boxes):
            crop = image.crop(box)
            name = f"crops/{index:03d}.png"
            crop.save(out / name)
            text, prob = recognizer.predict(crop, return_prob=True)
            lines.append(f"{name}\t{text}")
            pen.rectangle(box, outline="red", width=2)
            print(f"{prob:.2f}  {box}  {text}")
        drawing.save(out / "boxes.jpg")
        (out / "labels.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"trang {number}: {len(boxes)} box, detection {detect_seconds:.1f}s, "
              f"recognition {time.time() - start:.1f}s, xem {out}")


if __name__ == "__main__":
    main()
