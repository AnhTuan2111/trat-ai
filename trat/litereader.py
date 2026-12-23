"""Model đọc dòng chữ cỡ nhỏ, đọc lượt đầu cho trat-ocr để trang ra nhanh hơn (issue #67).

VietOCR (trat/recognizer.py) đọc tốt nhưng phần ảnh của nó là VGG19, trên CPU của cụm mỗi dòng mất khoảng hai giây của một nhân,
nên trang vài chục dòng mất bảy tới chín giây riêng cho việc đọc. Model ở đây có phần ảnh nhẹ hơn chừng mười lần và đọc cả dòng
trong một lượt (CTC) thay vì sinh từng chữ. Dòng nào nó không chắc thì server/engine.py đưa cho VietOCR đọc lại, nên chữ khó vẫn
do model lớn quyết.

Ảnh vào là ảnh xám cao 32 px; dòng dài hơn 768 px ở cỡ ấy thì bóp ngang cho vừa. Train bằng scripts/train_lite.py.
"""
from pathlib import Path

import numpy as np
import torch
from torch import nn

HEIGHT, MAX_WIDTH = 32, 768


class Residual(nn.Module):
    def __init__(self, c: int):
        super().__init__()
        self.body = nn.Sequential(nn.Conv2d(c, c, 3, padding=1, bias=False), nn.BatchNorm2d(c), nn.ReLU(inplace=True),
                                  nn.Conv2d(c, c, 3, padding=1, bias=False), nn.BatchNorm2d(c))
        self.act = nn.ReLU(inplace=True)

    def forward(self, x):
        return self.act(x + self.body(x))


def down(a: int, b: int, stride) -> nn.Sequential:
    return nn.Sequential(nn.Conv2d(a, b, 3, stride=stride, padding=1, bias=False), nn.BatchNorm2d(b), nn.ReLU(inplace=True))


class LiteNet(nn.Module):
    """Ảnh 1 x 32 x W thành W/4 bước, mỗi bước là điểm của từng ký tự và ô trống (chỉ số 0)."""

    def __init__(self, classes: int, widths=(32, 64, 128, 192), blocks=(1, 2, 3, 2), layers: int = 2):
        super().__init__()
        a, b, c, d = widths
        self.image = nn.Sequential(
            down(1, a, 2), *[Residual(a) for _ in range(blocks[0])],
            down(a, b, 2), *[Residual(b) for _ in range(blocks[1])],
            down(b, c, (2, 1)), *[Residual(c) for _ in range(blocks[2])],
            down(c, d, (2, 1)), *[Residual(d) for _ in range(blocks[3])],
            nn.Conv2d(d, d, (2, 1), bias=False), nn.BatchNorm2d(d), nn.ReLU(inplace=True))
        self.place = nn.Conv1d(d, d, 7, padding=3, groups=d)  # cho attention biết thứ tự các bước
        self.context = nn.TransformerEncoder(nn.TransformerEncoderLayer(d, 4, d * 3, dropout=0.1, batch_first=True, norm_first=True), layers,
                                             enable_nested_tensor=False)
        self.head = nn.Sequential(nn.LayerNorm(d), nn.Linear(d, classes + 1))

    def forward(self, x, mask=None):
        f = self.image(x).squeeze(2)
        f = f + self.place(f)
        return self.head(self.context(f.transpose(1, 2), src_key_padding_mask=mask))


def to_input(crop) -> torch.Tensor:
    """Ảnh dòng (PIL) thành tensor 1 x 32 x W, giá trị -1 tới 1; W chia hết cho 4."""
    from PIL import Image
    gray = crop.convert("L")
    width = min(MAX_WIDTH, max(16, round(gray.width * HEIGHT / max(1, gray.height))))
    width = (width + 3) // 4 * 4
    return torch.from_numpy(np.asarray(gray.resize((width, HEIGHT), Image.BILINEAR), dtype=np.float32) / 127.5 - 1)[None]


class LiteReader:
    def __init__(self, weights: str | Path):
        saved = torch.load(weights, map_location="cpu", weights_only=True)
        self.chars = saved["chars"]
        self.sure = float(saved.get("sure", 0.99))  # ngưỡng chọn trên tập val lúc phát hành, dòng dưới ngưỡng thì VietOCR đọc lại
        self.net = LiteNet(len(self.chars), **saved.get("shape", {}))
        self.net.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in saved["state"].items()})
        self.net.eval()

    @torch.inference_mode()
    def read(self, crop) -> tuple[str, float]:
        """Chữ của dòng và độ chắc: xác suất model gán cho cả chuỗi chữ ấy, cộng qua mọi cách dóng chữ vào các bước (CTC). Trên tập val,
        70% số dòng chắc nhất theo cách này đúng trọn 99,5%; lấy bước thấp nhất thì chỉ 93,6%, vì bước nằm giữa hai chữ lúc nào
        cũng phân vân."""
        logs = self.net(to_input(crop)[None])[0].log_softmax(-1)
        ids = logs.argmax(-1).tolist()
        chain = [i for k, i in enumerate(ids) if i and (k == 0 or ids[k - 1] != i)]
        if not chain:
            return "", 0.0
        loss = torch.nn.functional.ctc_loss(logs[:, None], torch.tensor([chain]), torch.tensor([len(ids)]),
                                            torch.tensor([len(chain)]), reduction="sum")
        return " ".join("".join(self.chars[i - 1] for i in chain).split()), float((-loss).exp())
