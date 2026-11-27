"""Sinh ảnh một dòng chữ kèm label, giả lập văn bản scan có con dấu đỏ đè lên.

    python -m scripts.make_lines data/train 2000 --seed 1

Ghi ảnh vào data/train/ và label vào data/train.txt. Seed khác nhau thì ra bộ ảnh khác nhau.
"""
import argparse
import math
import random
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = [f"C:/Windows/Fonts/{name}" for name in ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "arial.ttf")]
PLACES = ["Hà Nội", "Đồng Tháp", "Cao Lãnh", "Thừa Thiên Huế", "Quảng Ngãi", "Cần Thơ", "Đắk Lắk", "Lạng Sơn"]
AGENCIES = ["UBND", "SNV", "STC", "SGDĐT", "HĐND", "VPUBND", "BQLDA", "TTHC"]
KINDS = ["QĐ", "TB", "KH", "BC", "TTr", "CV", "GM", "NQ"]
POSITIONS = ["GIÁM ĐỐC", "CHỦ TỊCH", "PHÓ CHỦ TỊCH", "TRƯỞNG PHÒNG", "KT. GIÁM ĐỐC", "CHÁNH VĂN PHÒNG", "TL. CHỦ TỊCH"]
SURNAMES = ["Nguyễn", "Trần", "Lê", "Phạm", "Huỳnh", "Đặng", "Bùi", "Võ", "Đỗ", "Ngô"]
NAMES = ["Văn Hưởng", "Thị Bưởi", "Đức Thắng", "Ngọc Ánh", "Quốc Việt", "Thị Mỹ Lệ", "Hữu Nghĩa", "Thanh Trường"]
VERBS = ["phê duyệt", "ban hành", "điều chỉnh", "bãi bỏ", "triển khai", "tổng kết", "thẩm định", "nghiệm thu"]
OBJECTS = ["kế hoạch sử dụng ngân sách", "quy chế văn thư lưu trữ", "đề án chuyển đổi số", "danh mục hồ sơ lưu trữ",
           "chương trình cải cách hành chính", "dự toán kinh phí thường xuyên", "quy trình xử lý văn bản đến"]


def random_text(rng: random.Random) -> str:
    return rng.choice([
        lambda: f"Số: {rng.randint(1, 4999)}/{rng.choice(KINDS)}-{rng.choice(AGENCIES)}",
        lambda: f"{rng.choice(PLACES)}, ngày {rng.randint(1, 31):02d} tháng {rng.randint(1, 12):02d} năm {rng.randint(2015, 2027)}",
        lambda: rng.choice(POSITIONS),
        lambda: f"{rng.choice(SURNAMES)} {rng.choice(NAMES)}",
        lambda: f"Về việc {rng.choice(VERBS)} {rng.choice(OBJECTS)}",
        lambda: f"Điều {rng.randint(1, 9)}. {rng.choice(VERBS).capitalize()} {rng.choice(OBJECTS)}",
        lambda: f"- Như Điều {rng.randint(2, 9)};",
    ])()


def draw_line(text: str, rng: random.Random) -> Image.Image:
    font = ImageFont.truetype(rng.choice(FONTS), rng.randint(24, 36))
    left, top, right, bottom = font.getbbox(text)
    pad = rng.randint(4, 12)
    image = Image.new("RGB", (int(right - left) + 2 * pad, int(bottom - top) + 2 * pad), (rng.randint(235, 255),) * 3)
    ImageDraw.Draw(image).text((pad - left, pad - top), text, font=font, fill=(rng.randint(0, 70),) * 3)
    return image


def stamp(image: Image.Image, rng: random.Random) -> Image.Image:
    """Vẽ một phần con dấu tròn đỏ, mực hơi trong, đè lên dòng chữ."""
    width, height = image.size
    radius = rng.randint(90, 130)
    cx, cy = rng.uniform(0, width), height / 2 + rng.uniform(-radius, radius)
    layer = Image.new("RGBA", image.size, (0, 0, 0, 0))
    pen = ImageDraw.Draw(layer)
    ink = (rng.randint(190, 230), rng.randint(20, 60), rng.randint(30, 70), rng.randint(130, 220))
    for r, line_width in ((radius, 5), (radius * 0.93, 2), (radius * 0.6, 3)):
        pen.ellipse((cx - r, cy - r, cx + r, cy + r), outline=ink, width=line_width)
    font = ImageFont.truetype(FONTS[1], 24)
    letters = "ỦY BAN NHÂN DÂN TỈNH CỘNG HÒA XÃ HỘI CHỦ NGHĨA"
    for i, letter in enumerate(letters):
        angle = 2 * math.pi * i / len(letters)
        r = radius * 0.77
        pen.text((cx + r * math.cos(angle), cy + r * math.sin(angle)), letter, font=font, fill=ink, anchor="mm")
    return Image.alpha_composite(image.convert("RGBA"), layer).convert("RGB")


def scan(image: Image.Image, rng: random.Random) -> Image.Image:
    """Nghiêng nhẹ, mờ, thêm nhiễu như ảnh qua máy scan."""
    image = image.rotate(rng.uniform(-1, 1), expand=True, fillcolor=image.getpixel((0, 0)), resample=Image.BICUBIC)
    image = image.filter(ImageFilter.GaussianBlur(rng.uniform(0, 0.9)))
    noise = np.random.default_rng(rng.getrandbits(32)).normal(0, rng.uniform(2, 12), (image.height, image.width, 1))
    return Image.fromarray(np.clip(np.array(image) + noise, 0, 255).astype("uint8"))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("count", type=int)
    parser.add_argument("--seed", type=int, required=True)
    args = parser.parse_args()

    rng = random.Random(args.seed)
    args.folder.mkdir(parents=True, exist_ok=True)
    lines = []
    for i in range(args.count):
        text = random_text(rng)
        image = draw_line(text, rng)
        # khoảng ba phần mười số dòng để sạch, cho model khỏi quên cách đọc dòng không có dấu
        if rng.random() < 0.7:
            image = stamp(image, rng)
        scan(image, rng).save(args.folder / f"{i:05d}.png")
        lines.append(f"{args.folder.name}/{i:05d}.png\t{text}")
    labels = args.folder.with_suffix(".txt")
    labels.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"đã ghi {args.count} ảnh vào {args.folder}, label vào {labels}")


if __name__ == "__main__":
    main()
