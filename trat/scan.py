"""Giả lập bản scan từ ảnh trang sạch, dùng khi đánh giá chỗ điền và khi cắt dòng test từ PDF."""
import io
import random

import numpy as np
from PIL import Image, ImageFilter


def scan_like(image: Image.Image, seed: int) -> Image.Image:
    """Giả lập bản scan: thu nhỏ rồi phóng lại, mờ, nhiễu, nén JPEG. Không xoay để toạ độ đáp án còn dùng được."""
    rng = random.Random(seed)
    small = image.resize((int(image.width * 0.7), int(image.height * 0.7)), Image.BILINEAR)
    image = small.resize(image.size, Image.BILINEAR).filter(ImageFilter.GaussianBlur(rng.uniform(0.4, 1.0)))
    pixels = np.array(image).astype(np.float32) * rng.uniform(0.85, 1.0) + rng.uniform(0, 25)
    pixels += np.random.default_rng(seed).normal(0, rng.uniform(4, 10), pixels.shape[:2])[..., None]
    buffer = io.BytesIO()
    Image.fromarray(np.clip(pixels, 0, 255).astype("uint8")).save(buffer, "JPEG", quality=rng.randint(35, 60))
    return Image.open(buffer).convert("RGB")


VARIANTS = ("thumb", "jpeg", "photo")


def user_variant(image: Image.Image, kind: str, rng: random.Random | None = None):
    """Các dạng ảnh người dùng hay tải lên thay cho trang PDF, kèm hàm đổi toạ độ (x, y) từ ảnh gốc sang ảnh mới:
    thumb: ảnh xem trước vuông của các trang tải biểu mẫu, cả trang thu lại căn giữa trên nền trắng;
    jpeg: ảnh độ phân giải thấp nén mạnh, như ảnh chụp màn hình hay gửi qua Zalo;
    photo: ảnh chụp, trang nghiêng nhẹ trên nền bàn xám.
    rng None thì dùng tham số cố định của bộ test (scripts.sign_real variants): vuông 700, 72 dpi chất lượng 55,
    nghiêng 1,5 độ; có rng thì tham số ngẫu nhiên quanh các mức đó để train."""
    import math
    if kind == "thumb":
        side = rng.randint(500, 1000) if rng else 700
        k = side / max(image.size)
        canvas = Image.new("RGB", (side, side), "white")
        small = image.resize((round(image.width * k), round(image.height * k)), Image.BILINEAR)
        ox = (side - small.width) // 2
        canvas.paste(small, (ox, 0))
        return canvas, lambda x, y: (x * k + ox, y * k)
    if kind == "jpeg":
        k = (rng.uniform(60, 110) if rng else 72) / 150
        buffer = io.BytesIO()
        image.resize((round(image.width * k), round(image.height * k)), Image.BILINEAR).save(
            buffer, "JPEG", quality=rng.randint(35, 75) if rng else 55)
        return Image.open(io.BytesIO(buffer.getvalue())).convert("RGB"), lambda x, y: (x * k, y * k)
    if kind == "photo":
        angle = math.radians(rng.uniform(-2.5, 2.5) if rng else 1.5)
        pad = rng.randint(20, 120) if rng else 60
        gray = rng.randint(90, 170) if rng else 120
        canvas = Image.new("RGB", (image.width + 2 * pad, image.height + 2 * pad), (gray, gray, gray))
        canvas.paste(image, (pad, pad))
        cx, cy = canvas.width / 2, canvas.height / 2
        photo = canvas.rotate(math.degrees(angle), resample=Image.BILINEAR, fillcolor=(gray, gray, gray))

        def move(x, y):
            x, y = x + pad - cx, y + pad - cy
            return cx + x * math.cos(angle) + y * math.sin(angle), cy - x * math.sin(angle) + y * math.cos(angle)
        return photo, move
    raise ValueError(kind)


def move_box(box: list[float], fn) -> list[float]:
    """Khung sau phép đổi toạ độ fn(x, y): khung bao bốn góc."""
    pts = [fn(box[0], box[1]), fn(box[2], box[1]), fn(box[0], box[3]), fn(box[2], box[3])]
    return [round(min(p[0] for p in pts), 1), round(min(p[1] for p in pts), 1),
            round(max(p[0] for p in pts), 1), round(max(p[1] for p in pts), 1)]
