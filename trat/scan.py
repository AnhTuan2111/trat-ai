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
