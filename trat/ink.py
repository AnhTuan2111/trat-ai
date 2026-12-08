"""Bỏ mực màu (dấu đỏ, chữ ký mực xanh) trên ảnh trang trước khi tìm dòng chữ (issue #27).

Dấu đỏ đè lên chữ đầu của tên người ký thì PP-OCR tìm dòng bắt đầu sau chữ đó, nên "Trần Thanh Mẫn" thành "Thanh Mẫn".
Lấy kênh sáng nhất (max R, G, B) làm ảnh xám: mực đỏ, mực xanh có ít nhất một kênh sáng nên thành gần trắng, còn chữ in
đen tối ở cả ba kênh nên giữ nguyên.
"""
import numpy as np
from PIL import Image


def drop_ink(image: Image.Image, keep_top: float = 0.0) -> Image.Image:
    """Ảnh đã bỏ mực màu. keep_top là phần phía trên trang giữ nguyên ảnh gốc (0,35 là giữ phần có số, ngày)."""
    pixels = np.array(image.convert("RGB"))
    start = int(pixels.shape[0] * keep_top)
    brightest = pixels[start:].max(axis=2)
    pixels[start:] = brightest[:, :, None]
    return Image.fromarray(pixels)
