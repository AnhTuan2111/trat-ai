"""Gom dữ liệu chữ viết tay và chữ in thành bộ dòng cho VietOCR: ảnh cao 64 px, tệp label <ảnh><tab><chữ>.

    uv run --no-project --with pyarrow --with pillow --with numpy python scripts/hw_data.py --out C:/trat-data/handwriting/build2

Nguồn (đều chỉ dùng phi thương mại, xem docs/research/handwriting-ocr.md):
- Cinnamon: ảnh địa chỉ viết tay, nhãn đã soát tay từng ảnh ở labels_fixed.json (ảnh cắt mất chữ hay gạch xoá đã bỏ).
  Bộ này không ghi người viết, nên chia train/val/test ngẫu nhiên theo ảnh với seed cố định.
- HenryBui/vietnamese_handwriting_line_ocr: giữ nguyên tập test của tác giả, tách 300 dòng train làm val.
- Dòng chữ in lấy từ danh sách train chữ in (--printed, mặc định là danh sách train của trat-ocr v3), một phần giữ sạch,
  một phần làm cũ như bản scan, để model mới không quên chữ in. Val thêm dòng chữ in từ danh sách val (--printed-val),
  không lấy dòng nào của test.

Bản đầu chỉ trộn 3.000 dòng chữ in sạch nên model đọc chữ viết tay tốt hơn nhưng đọc bản scan kém đi (CER trên
gov_test_scan từ 0,15% lên 0,76%); bản này tăng phần chữ in và thêm bản scan của cả chữ in lẫn chữ viết tay.

Bản scan ở đây do hàm degrade tự làm, khoảng tham số rộng hơn trat/scan.py (hàm dựng tập test scan) và thêm xoay nhẹ,
để model không học thuộc đúng một kiểu làm cũ của tập test. Hai hàm vẫn cùng một họ biến đổi (thu nhỏ, mờ, nhiễu,
nén JPEG), nên điểm trên tập test scan có thể đẹp hơn trên bản scan thật.

Ảnh thu về cao 64 px vì VietOCR chỉ đọc ở 32 px, nhờ vậy bộ dữ liệu đủ nhỏ để đẩy lên máy GPU thuê.
Thứ tự gọi rnd ở phần Cinnamon, HenryBui giữ như bản đầu, nên test_cinnamon và test_henry không đổi giữa hai bản.

Bản ba thêm ảnh chụp chữ viết tay gom từ web (--web, nhãn đọc tay ở labels2.json) lên trên một bản đã dựng (--base):

    python scripts/hw_data.py --base build2 --web ~/trat-data/handwriting/web --out build3web

Thư mục --out chỉ chứa ảnh web và các tệp danh sách mới; khi train thì giải nén nó đè lên thư mục --base. Ảnh web chia
theo tờ giấy (tên ảnh bỏ đuôi _NN, cộng các cặp cùng văn bản trong same_doc.txt), vì các dòng cùng tờ có cùng nét chữ.
"""
import argparse
import io
import json
import random
import unicodedata
from pathlib import Path

import numpy as np
import pyarrow.parquet as pq
from PIL import Image, ImageFilter

HEIGHT = 64


def save(im: Image.Image, path: Path) -> None:
    im = im.convert("RGB")
    w = max(8, round(im.width * HEIGHT / im.height))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.resize((w, HEIGHT), Image.LANCZOS).save(path, quality=92)


def degrade(im: Image.Image, rng: random.Random) -> Image.Image:
    """Làm cũ một dòng như qua máy scan hay chụp lại: xoay nhẹ, thu nhỏ rồi phóng lại, mờ, đổi sáng tối, nhiễu, JPEG."""
    im = im.convert("RGB")
    if rng.random() < 0.5:
        im = im.rotate(rng.uniform(-0.8, 0.8), expand=True, fillcolor=im.getpixel((0, 0)), resample=Image.BICUBIC)
    scale = rng.uniform(0.45, 0.9)
    small = im.resize((max(8, int(im.width * scale)), max(8, int(im.height * scale))), Image.BILINEAR)
    im = small.resize(im.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(rng.uniform(0.2, 1.2)))
    pixels = np.array(im).astype(np.float32) * rng.uniform(0.8, 1.0) + rng.uniform(0, 30)
    pixels += np.random.default_rng(rng.getrandbits(32)).normal(0, rng.uniform(3, 14), pixels.shape[:2])[..., None]
    buffer = io.BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype("uint8")).save(buffer, "JPEG", quality=rng.randint(25, 75))
    return Image.open(buffer).convert("RGB")


def nfc(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def add_web(args: argparse.Namespace) -> None:
    """Thêm dòng chữ viết tay chụp từ web vào danh sách của bản --base, chia train/val/test_web theo tờ giấy."""
    labels = json.load(open(args.web / "labels2.json", encoding="utf-8"))
    parent = {}

    def root(doc: str) -> str:
        while parent.get(doc, doc) != doc:
            doc = parent[doc]
        return doc

    for row in (args.web / "same_doc.txt").read_text(encoding="utf-8").splitlines():
        if row.strip() and not row.startswith("#"):
            first, *others = row.split()
            for other in others:
                parent[root(other)] = root(first)
    groups: dict[str, list[str]] = {}
    for key in sorted(labels):
        groups.setdefault(root(key.rsplit("_", 1)[0]), []).append(key)
    order = sorted(groups)
    random.Random(2026).shuffle(order)

    lists = {name: (args.base / f"{name}.txt").read_text(encoding="utf-8").splitlines()
             for name in ("train", "val", "test_cinnamon", "test_henry")}
    lists["test_web"] = []
    total, seen = len(labels), 0
    aug = random.Random(11)
    web_train = []
    for group in order:
        split = "test_web" if seen < total * 0.15 else "val" if seen < total * 0.22 else "train"
        for key in groups[group]:
            rel = f"web/{Path(key).stem}.jpg"
            save(Image.open(args.web / "lines2" / key), args.out / rel)
            line = f"{rel}\t{nfc(labels[key])}"
            (web_train if split == "train" else lists[split]).append(line)
            seen += 1
    # Ảnh web ít hơn nhiều so với Cinnamon, HenryBui và chữ in, nên mỗi dòng train lặp lại --web-repeat lần, mỗi lần
    # thêm một bản làm cũ khác nhau.
    for line in web_train:
        rel, text = line.split("\t", 1)
        lists["train"] += [line] * args.web_repeat
        for r in range(args.web_repeat):
            scan_rel = rel.replace("web/", f"web/scan{r}_", 1)
            save(degrade(Image.open(args.out / rel), aug), args.out / scan_rel)
            lists["train"].append(f"{scan_rel}\t{text}")
    aug.shuffle(lists["train"])
    for name, rows in lists.items():
        (args.out / f"{name}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        print(name, len(rows))
    print("web groups", len(order), "web train lines", len(web_train))


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--base", type=Path, help="bản đã dựng để thêm ảnh web lên trên (đi cùng --web)")
    p.add_argument("--web", type=Path, help="thư mục ảnh chữ viết tay gom từ web: lines2/, labels2.json, same_doc.txt")
    p.add_argument("--web-repeat", type=int, default=2, help="số lần lặp mỗi dòng web trong train")
    p.add_argument("--cinnamon", type=Path, default=Path("C:/trat-data/handwriting/cinnamon"))
    p.add_argument("--henry", type=Path, default=Path("C:/trat-data/handwriting/henrybui/data"))
    p.add_argument("--printed", type=Path, default=Path("experiments/lists/mixgovdocs2_train.txt"))
    p.add_argument("--printed-val", type=Path, default=Path("experiments/lists/mixgovdocs2_val.txt"))
    p.add_argument("--printed-n", type=int, default=14000, help="số dòng chữ in sạch trộn vào train")
    p.add_argument("--printed-scan-n", type=int, default=14000, help="số dòng chữ in khác, làm cũ như bản scan")
    p.add_argument("--hw-scan", type=float, default=1.0, help="tỉ lệ dòng viết tay train được thêm một bản làm cũ")
    p.add_argument("--val-printed-n", type=int, default=300, help="số dòng chữ in thêm vào val, mỗi kiểu sạch và scan")
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    if args.web:
        add_web(args)
        return
    rnd = random.Random(2026)
    lists: dict[str, list[str]] = {"train": [], "val": [], "test_cinnamon": [], "test_henry": []}

    labels = json.load(open(args.cinnamon / "labels_fixed.json", encoding="utf-8"))
    keys = sorted(labels)
    rnd.shuffle(keys)
    n_test, n_val = round(len(keys) * 0.15), round(len(keys) * 0.07)
    for i, key in enumerate(keys):
        split = "test_cinnamon" if i < n_test else "val" if i < n_test + n_val else "train"
        rel = f"cinnamon/{Path(key).stem}.jpg"
        save(Image.open(args.cinnamon / "vn_handwritten_images/data" / key), args.out / rel)
        lists[split].append(f"{rel}\t{nfc(labels[key])}")

    henry_train = []
    for part in sorted(args.henry.glob("*.parquet")):
        for j, row in enumerate(pq.read_table(part).to_pylist()):
            rel = f"henry/{part.stem}_{j:05d}.jpg"
            save(Image.open(io.BytesIO(row["image"]["bytes"])), args.out / rel)
            line = f"{rel}\t{nfc(row['content'])}"
            (lists["test_henry"] if part.name.startswith("test") else henry_train).append(line)
    rnd.shuffle(henry_train)
    lists["val"] += henry_train[:300]
    lists["train"] += henry_train[300:]

    # phần mới dùng rng riêng để không đụng tới cách chia ở trên
    aug = random.Random(7)
    for line in list(lists["train"]):
        if aug.random() < args.hw_scan:
            rel, text = line.split("\t", 1)
            scan_rel = rel.replace("/", "/scan_", 1)
            save(degrade(Image.open(args.out / rel), aug), args.out / scan_rel)
            lists["train"].append(f"{scan_rel}\t{text}")

    def add_printed(rows: list[str], split: str, folder: str, n_clean: int, n_scan: int) -> None:
        picked = aug.sample(rows, n_clean + n_scan)
        for k, line in enumerate(picked):
            src, text = line.split("\t", 1)
            image = Image.open(src)
            kind = "clean" if k < n_clean else "scan"
            if kind == "scan":
                image = degrade(image, aug)
            rel = f"{folder}/{kind}_{k:05d}.jpg"
            save(image, args.out / rel)
            lists[split].append(f"{rel}\t{text}")

    printed = Path(args.printed).read_text(encoding="utf-8").splitlines()
    add_printed(printed, "train", "printed", args.printed_n, args.printed_scan_n)
    printed_val = Path(args.printed_val).read_text(encoding="utf-8").splitlines()
    add_printed(printed_val, "val", "printed_val", args.val_printed_n, args.val_printed_n)

    rnd.shuffle(lists["train"])
    for name, rows in lists.items():
        (args.out / f"{name}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        print(name, len(rows))


if __name__ == "__main__":
    main()
