"""Làm xấu ảnh dòng chữ lúc train trat-ocr, theo những kiểu hỏng gặp ở ảnh người dùng gửi thật.

Bộ ImgAugTransform mặc định của VietOCR chỉ làm mờ nhẹ, thêm nhiễu và đổi màu chút ít. Ảnh chụp bằng điện thoại, bản
photo nhiều đời, bản fax hay ảnh chuyển qua Zalo hỏng nặng hơn nhiều: chữ nhoè vì rung tay, độ phân giải thấp rồi bị
nén JPEG, bóng tay đổ lên một nửa dòng, giấy ố, mực nhạt hay nét đậm dính vào nhau, dòng còn nghiêng vài độ sau khi đã
nắn trang. Mỗi ảnh train lấy ngẫu nhiên vài kiểu trong số đó, mức hỏng cũng ngẫu nhiên, nên model gặp đủ kiểu mà một
lượt train vẫn còn phần lớn ảnh dễ đọc. Chữ của dòng không đổi, nên nhãn người đã gắn vẫn đúng.
"""
import io
import random

import cv2
import numpy as np
from PIL import Image


def _motion_blur(img: np.ndarray, rng: random.Random) -> np.ndarray:
    size = rng.choice([3, 5, 7, 9])
    kernel = np.zeros((size, size), np.float32)
    kernel[size // 2, :] = 1.0
    angle = rng.uniform(0, 180)
    m = cv2.getRotationMatrix2D((size / 2 - 0.5, size / 2 - 0.5), angle, 1.0)
    kernel = cv2.warpAffine(kernel, m, (size, size))
    kernel /= max(kernel.sum(), 1e-6)
    return cv2.filter2D(img, -1, kernel)


def _gauss_blur(img: np.ndarray, rng: random.Random) -> np.ndarray:
    return cv2.GaussianBlur(img, (0, 0), rng.uniform(0.6, 2.2))


def _low_res(img: np.ndarray, rng: random.Random) -> np.ndarray:
    h, w = img.shape[:2]
    factor = rng.uniform(0.3, 0.7)
    small = cv2.resize(img, (max(4, int(w * factor)), max(4, int(h * factor))), interpolation=cv2.INTER_AREA)
    return cv2.resize(small, (w, h), interpolation=rng.choice([cv2.INTER_LINEAR, cv2.INTER_NEAREST, cv2.INTER_CUBIC]))


def _jpeg(img: np.ndarray, rng: random.Random) -> np.ndarray:
    buffer = io.BytesIO()
    Image.fromarray(img).save(buffer, format="JPEG", quality=rng.randint(8, 45))
    return np.array(Image.open(io.BytesIO(buffer.getvalue())).convert("RGB"))


def _noise(img: np.ndarray, rng: random.Random) -> np.ndarray:
    sigma = rng.uniform(5, 28)
    noise = np.random.default_rng(rng.randint(0, 2**31)).normal(0, sigma, img.shape)
    return np.clip(img.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def _speckle(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Chấm đen, chấm trắng của bản photo, bản fax."""
    out = img.copy()
    gen = np.random.default_rng(rng.randint(0, 2**31))
    amount = rng.uniform(0.002, 0.02)
    mask = gen.random(img.shape[:2])
    out[mask < amount / 2] = 0
    out[mask > 1 - amount / 2] = 255
    return out


def _shadow(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Bóng tay hay bóng điện thoại đổ chéo qua dòng: một nửa dòng tối đi, biên bóng mềm."""
    h, w = img.shape[:2]
    x = np.linspace(-1, 1, w)[None, :]
    y = np.linspace(-1, 1, h)[:, None]
    angle = rng.uniform(0, np.pi)
    edge = np.cos(angle) * x + np.sin(angle) * y * (h / max(w, 1)) - rng.uniform(-0.6, 0.6)
    soft = 1 / (1 + np.exp(-edge * rng.uniform(4, 25)))
    dark = rng.uniform(0.35, 0.75)
    factor = 1 - (1 - dark) * soft
    return np.clip(img.astype(np.float32) * factor[:, :, None], 0, 255).astype(np.uint8)


def _contrast(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Mực nhạt trên giấy xám: kéo chữ và nền lại gần nhau."""
    low, high = rng.uniform(40, 130), rng.uniform(170, 240)
    return np.clip(low + img.astype(np.float32) / 255 * (high - low), 0, 255).astype(np.uint8)


def _paper(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Giấy ố vàng hay ánh đèn vàng, đèn xanh: nhân mỗi kênh màu một hệ số."""
    tint = np.array([rng.uniform(0.75, 1.0), rng.uniform(0.7, 1.0), rng.uniform(0.5, 1.0)], np.float32)
    rng.shuffle(tint)
    return np.clip(img.astype(np.float32) * tint, 0, 255).astype(np.uint8)


def _ink_width(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Nét mực đậm dính nhau (bản photo đậm) hay mảnh đứt (máy in hết mực)."""
    kernel = np.ones((2, 2), np.uint8)
    return cv2.erode(img, kernel) if rng.random() < 0.5 else cv2.dilate(img, kernel)


def _tilt(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Dòng còn nghiêng hay méo phối cảnh nhẹ sau khi đã nắn trang."""
    h, w = img.shape[:2]
    jitter = lambda: rng.uniform(-0.12, 0.12) * h
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    dst = np.float32([[jitter(), jitter()], [w + jitter(), jitter()], [w + jitter(), h + jitter()],
                      [jitter(), h + jitter()]])
    angle = rng.uniform(-2.5, 2.5)
    m = cv2.getPerspectiveTransform(src, dst)
    out = cv2.warpPerspective(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE)
    r = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(out, r, (w, h), borderMode=cv2.BORDER_REPLICATE)


def _crop_edge(img: np.ndarray, rng: random.Random) -> np.ndarray:
    """Khung dòng cắt hụt hay thừa vài điểm ảnh ở trên dưới, như model tìm dòng trên ảnh xấu."""
    h, w = img.shape[:2]
    top, bottom = rng.randint(-3, 3), rng.randint(-3, 3)
    pad = max(0, -top), max(0, -bottom)
    out = cv2.copyMakeBorder(img, pad[0], pad[1], 0, 0, cv2.BORDER_REPLICATE)
    y0, y1 = max(0, top), out.shape[0] - max(0, bottom)
    if y1 - y0 < h // 2:
        return img
    # VietOCR gom lô theo chiều rộng tính lúc dựng LMDB, nên ảnh phải giữ nguyên kích thước, không thì lô lệch cỡ
    return cv2.resize(out[y0:y1], (w, h), interpolation=cv2.INTER_LINEAR)


OPS = [(_motion_blur, 0.25), (_gauss_blur, 0.25), (_low_res, 0.35), (_jpeg, 0.4), (_noise, 0.3), (_speckle, 0.15),
       (_shadow, 0.25), (_contrast, 0.3), (_paper, 0.3), (_ink_width, 0.2), (_tilt, 0.35), (_crop_edge, 0.3)]


class UglyAug:
    """Gọi như ImgAugTransform của VietOCR: nhận ảnh PIL, trả ảnh PIL. clean là tỉ lệ ảnh để nguyên."""

    def __init__(self, clean: float = 0.15, seed: int | None = None):
        self.clean = clean
        self.rng = random.Random(seed)

    def __call__(self, image: Image.Image) -> Image.Image:
        if self.rng.random() < self.clean:
            return image
        img = np.array(image.convert("RGB"))
        ops = [op for op, p in OPS if self.rng.random() < p]
        self.rng.shuffle(ops)
        for op in ops:
            img = op(img, self.rng)
        return Image.fromarray(img)
