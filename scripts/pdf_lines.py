"""Cắt ảnh từng dòng chữ thật từ PDF có lớp text, label lấy luôn từ lớp text, không phải gõ tay.

    python -m scripts.pdf_lines pages/public experiments/data
    python -m scripts.pdf_lines <thư mục PDF> <thư mục ra> --test tên1,tên2 --val tên3   (tên văn bản, không có đuôi .pdf)

Ghi ra experiments/data/:
    real/<văn bản>/...png          ảnh dòng, vẽ trang ở nhiều mức DPI để model gặp nhiều cỡ chữ
    real_train.txt                 dòng của các văn bản dùng để train
    real_test.txt                  dòng của TEST_DOCS, không bao giờ đưa vào train
    real_test_scan.txt             cùng các dòng đó nhưng cắt từ trang đã giả lập bản scan
    real_val.txt                   dòng của VAL_DOCS
Tách train và test theo văn bản, không theo dòng: các dòng cùng một văn bản giống nhau về phông, cỡ chữ,
nếu chia lẫn thì điểm test đẹp giả.
"""
import argparse
import random
import zlib
from pathlib import Path


from trat import pdf_text
from trat.scan import scan_like
from trat.recognizer import load_config

TEST_DOCS = {"p20", "p21", "p24", "p26", "p27", "1308_qd-ttg_18072026_3-signed.signed"}
# finetune.py chọn bản tốt nhất theo tập val, nên val cũng phải là văn bản riêng, không lấy từ test
VAL_DOCS = {"p28", "tcbc-t9-2026.signed"}
MAX_PAGES = 6
VOCAB = set(load_config("vgg_seq2seq")["vocab"])


def page_lines(page, dpi: int):
    """Gom từ thành dòng theo toạ độ, tách dòng ở khoảng trống rộng (hai cột trên cùng một hàng),
    rồi hỏi lại lớp text đúng vùng đó để lấy chữ có dấu cách thật."""
    words = sorted(pdf_text.pieces(page, dpi), key=lambda w: (w.box[1] + w.box[3]) / 2)
    rows, current = [], []
    for word in words:
        if current:
            last = current[-1]
            overlap = min(last.box[3], word.box[3]) - max(last.box[1], word.box[1])
            if overlap < 0.5 * min(last.box[3] - last.box[1], word.box[3] - word.box[1]):
                rows.append(current)
                current = []
        current.append(word)
    if current:
        rows.append(current)
    scale = dpi / 72
    height = page.get_size()[1]
    textpage = page.get_textpage()
    for row in rows:
        row.sort(key=lambda w: w.box[0])
        line_height = sorted(w.box[3] - w.box[1] for w in row)[len(row) // 2]
        start = 0
        for i in range(1, len(row) + 1):
            if i == len(row) or row[i].box[0] - row[i - 1].box[2] > 1.5 * line_height:
                part = row[start:i]
                box = (min(w.box[0] for w in part), min(w.box[1] for w in part),
                       max(w.box[2] for w in part), max(w.box[3] for w in part))
                text = textpage.get_text_bounded(box[0] / scale, height - box[3] / scale,
                                                 box[2] / scale, height - box[1] / scale)
                # ô bảng xuống dòng thì hai dòng chữ dính vào một khung, label sẽ sai, nên bỏ
                if box[3] - box[1] < 1.6 * line_height:
                    yield box, " ".join(text.split())
                start = i


def keep(text: str) -> bool:
    return 3 <= len(text) <= 100 and all(c in VOCAB for c in text) and "__" not in text and ".." not in text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--test", help="các văn bản làm tập test, cách nhau bằng dấu phẩy")
    parser.add_argument("--val", help="các văn bản làm tập val, cách nhau bằng dấu phẩy")
    args = parser.parse_args()
    source, out = args.source, args.out
    test_docs = set(args.test.split(",")) if args.test is not None else TEST_DOCS
    val_docs = set(args.val.split(",")) if args.val is not None else VAL_DOCS
    lists = {"real_train": [], "real_val": [], "real_test": [], "real_test_scan": []}
    for path in sorted(source.glob("*.pdf")):
        pdf = pdf_text.open_pdf(path)
        if not pdf_text.has_good_text(pdf[0]):
            continue
        is_test = path.stem in test_docs
        rng = random.Random(zlib.crc32(path.name.encode()))
        folder = out / "real" / path.stem[:24]
        folder.mkdir(parents=True, exist_ok=True)
        count = 0
        for number in range(min(len(pdf), MAX_PAGES)):
            page = pdf[number]
            # test giữ một mức 150 DPI như find_fields; train đổi DPI để model gặp nhiều cỡ chữ
            dpi = 150 if is_test else rng.choice([110, 130, 150, 180, 200])
            image = pdf_text.render(page, dpi)
            scanned = scan_like(image, zlib.crc32(f"{path.name}{number}".encode())) if is_test else None
            for box, text in page_lines(page, dpi):
                if not keep(text):
                    continue
                pad = 0.12 * (box[3] - box[1])
                crop_box = (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)
                name = f"{number}_{count:04d}.png"
                image.crop(crop_box).save(folder / name)
                relative = (folder / name).relative_to(out).as_posix()
                if is_test:
                    scanned.crop(crop_box).save(folder / f"scan_{name}")
                    lists["real_test"].append(f"{relative}\t{text}")
                    lists["real_test_scan"].append(f"{(folder / f'scan_{name}').relative_to(out).as_posix()}\t{text}")
                else:
                    lists["real_val" if path.stem in val_docs else "real_train"].append(f"{relative}\t{text}")
                count += 1
        role = "test" if is_test else "val" if path.stem in val_docs else "train"
        print(f"{path.name[:40]:<40} {role:<5} {count} dòng")
    for name, lines in lists.items():
        (out / f"{name}.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"{name}: {len(lines)} dòng")


if __name__ == "__main__":
    main()
