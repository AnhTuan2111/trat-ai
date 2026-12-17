"""Model tìm vùng ký trên ảnh trang chưa ký (trat-sign-layout v2, issue #29): ConvNeXt-Tiny nhìn ảnh, đầu DETR nhỏ xét
quan hệ giữa các phần của trang rồi trả khung.

Mỗi loại khung (trat.signzone.LABELS) có `queries` query riêng (ghi trong model, bản cũ là QUERIES), nên query nào cũng
biết mình tìm gì và không cần ghép nhãn giữa các loại; trong một loại thì ghép khung đoán với khung đáp án bằng Hungarian
matching như DETR (văn bản liên tịch, mẫu biểu có hai, ba chữ ký). Mỗi query trả khung (cx, cy, w, h theo tỉ lệ trang) và
xác suất trang có khung đó.
"""
import math

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image
from scipy.optimize import linear_sum_assignment
from torch import nn

from trat.signzone import LABELS, LABELS_V1

QUERIES = 2  # số query mỗi loại của model cũ không ghi "queries"
WIDTH, HEIGHT = 640, 896  # ảnh trang A4 dọc thu về cỡ này; trang ngang thì xoay không đổi, chỉ co lại
MEAN = torch.tensor([0.485, 0.456, 0.406]).view(3, 1, 1)
STD = torch.tensor([0.229, 0.224, 0.225]).view(3, 1, 1)


def to_tensor(image: Image.Image, size: tuple[int, int] = (WIDTH, HEIGHT)) -> torch.Tensor:
    """Ảnh trang thành tensor 3xHxW: chuyển xám (màu không giúp đoán chỗ ký trên bản chưa ký), co về cỡ cố định size
    (rộng, cao); model lưu cỡ của nó trong SignNet.size."""
    gray = image.convert("L").resize(size, Image.BILINEAR)
    x = torch.from_numpy(np.asarray(gray, dtype=np.float32) / 255.0)[None].repeat(3, 1, 1)
    return (x - MEAN) / STD


class SignNet(nn.Module):
    def __init__(self, dim: int = 128, layers: int = 2, heads: int = 4, backbone_weights: str | None = None,
                 levels: int = 1, size: tuple[int, int] = (WIDTH, HEIGHT), queries: int = QUERIES,
                 labels: tuple[str, ...] = LABELS):
        """levels=2: đầu DETR đọc cả đặc trưng bước 16 điểm ảnh (384 kênh) lẫn bước 32 (768 kênh), vì ký nháy, ô số, ô
        ngày chỉ rộng vài mm, ở bước 32 chưa tới một ô lưới. labels: các loại khung model đoán, theo thứ tự khối query."""
        super().__init__()
        self.size = tuple(size)
        self.queries = queries
        self.labels = tuple(labels)
        self.thresholds: dict[str, float] = {}  # ngưỡng từng loại chọn trên val; loại thiếu thì dùng ngưỡng chung
        import torchvision
        backbone = torchvision.models.convnext_tiny(weights=None)
        if backbone_weights:
            backbone.load_state_dict(torch.load(backbone_weights, map_location="cpu", weights_only=True))
        self.features = backbone.features  # 8 khối; khối 0-5 ra bước 16 điểm ảnh, 384 kênh; khối 6-7 ra bước 32, 768 kênh
        self.levels = levels
        self.proj = nn.Conv2d(768, dim, 1)
        if levels == 2:
            self.proj16 = nn.Conv2d(384, dim, 1)
            self.level = nn.Embedding(2, dim)
        self.row = nn.Embedding(64, dim // 2)
        self.col = nn.Embedding(64, dim // 2)
        layer = nn.TransformerDecoderLayer(dim, heads, dim * 2, dropout=0.1, batch_first=True, norm_first=True)
        self.decoder = nn.TransformerDecoder(layer, layers)
        self.query = nn.Embedding(len(self.labels) * queries, dim)
        self.box = nn.Sequential(nn.Linear(dim, dim), nn.ReLU(), nn.Linear(dim, 4))
        self.score = nn.Linear(dim, 1)

    def head_parameters(self):
        return [p for n, p in self.named_parameters() if not n.startswith("features.")]

    def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        """x: Bx3xHxW. Trả boxes BxQx4 (cx, cy, w, h trong 0..1) và logits BxQ."""
        mid = self.features[:6](x)
        maps = [self.proj(self.features[6:](mid))]
        if self.levels == 2:
            maps.append(self.proj16(mid))
        memory = []
        for k, f in enumerate(maps):
            b, d, h, w = f.shape
            if self.levels == 2:  # vị trí theo tỉ lệ trang, để hai mức lưới cùng một hệ toạ độ
                rows = torch.linspace(0, 63, h, device=f.device).round().long()
                cols = torch.linspace(0, 63, w, device=f.device).round().long()
            else:  # model một mức (lượt train đầu) dùng thẳng chỉ số ô lưới
                rows, cols = torch.arange(h, device=f.device), torch.arange(w, device=f.device)
            pos = torch.cat([self.col(cols)[None].expand(h, w, d // 2),
                             self.row(rows)[:, None].expand(h, w, d // 2)], dim=-1).reshape(1, h * w, d)
            tokens = f.flatten(2).transpose(1, 2) + pos
            if self.levels == 2:
                tokens = tokens + self.level.weight[k]
            memory.append(tokens)
        out = self.decoder(self.query.weight[None].expand(b, -1, -1), torch.cat(memory, dim=1))
        return self.box(out).sigmoid(), self.score(out).squeeze(-1)


def xyxy(box: torch.Tensor) -> torch.Tensor:
    cx, cy, w, h = box.unbind(-1)
    return torch.stack([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], dim=-1)


def giou(a: torch.Tensor, b: torch.Tensor) -> torch.Tensor:
    """GIoU từng cặp, a: Nx4, b: Nx4, dạng xyxy."""
    lt, rb = torch.max(a[:, :2], b[:, :2]), torch.min(a[:, 2:], b[:, 2:])
    inter = (rb - lt).clamp(min=0).prod(-1)
    area_a, area_b = (a[:, 2:] - a[:, :2]).prod(-1), (b[:, 2:] - b[:, :2]).prod(-1)
    union = area_a + area_b - inter
    enclose = (torch.max(a[:, 2:], b[:, 2:]) - torch.min(a[:, :2], b[:, :2])).prod(-1)
    return inter / union.clamp(min=1e-6) - (enclose - union) / enclose.clamp(min=1e-6)


def loss(boxes: torch.Tensor, logits: torch.Tensor, targets: list[list[tuple[int, list[float]]]],
         queries: int = QUERIES, labels: int = len(LABELS), unknown: list[set[int]] | None = None) -> torch.Tensor:
    """targets[i]: các (chỉ số loại, khung cx cy w h theo tỉ lệ) của ảnh i; queries: số query mỗi loại; labels: số loại
    của model. Query không ghép với đáp án nào thì học xác suất 0. unknown[i]: các loại chưa ai khoanh trên ảnh i (trang
    chưa gắn nhãn chỗ trống, issue #54); khối query của các loại đó không bị tính loss xác suất."""
    present = torch.zeros_like(logits)
    weight = torch.ones_like(logits)
    for i, skip in enumerate(unknown or []):
        for label in skip:
            weight[i, label * queries:(label + 1) * queries] = 0
    pred, want = [], []
    for i, items in enumerate(targets):
        for label in range(labels):
            gold = [box for k, box in items if k == label][:queries]
            if not gold:
                continue
            q = slice(label * queries, (label + 1) * queries)
            g = torch.tensor(gold, device=boxes.device)
            p = boxes[i, q]
            cost = torch.cdist(p, g, p=1) - logits[i, q].sigmoid()[:, None]
            rows, cols = linear_sum_assignment(cost.detach().float().cpu().numpy())
            for r, c in zip(rows, cols):
                present[i, label * queries + r] = 1
                pred.append(p[r])
                want.append(g[c])
    bce = F.binary_cross_entropy_with_logits(logits, present, reduction="none")
    total = (bce * weight).sum() / weight.sum().clamp(min=1)
    if pred:
        p, g = torch.stack(pred), torch.stack(want)
        total = total + 5 * F.l1_loss(p, g) + 2 * (1 - giou(xyxy(p), xyxy(g))).mean()
    return total


def iou(a: list[float], b: list[float]) -> float:
    inter = max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


@torch.no_grad()
def predict(model: SignNet, image: Image.Image, device: str = "cpu", threshold: float | None = 0.5) -> list[dict]:
    """Khung pixel trên ảnh gốc cho một trang. threshold=None thì dùng ngưỡng từng loại của model (model.thresholds, loại
    thiếu thì 0,5); có số thì một ngưỡng cho mọi loại. Hai khung cùng loại chồng nhau (IoU trên 0,5) thì giữ khung điểm
    cao hơn, vì khi có nhiều query một loại, hai query có thể cùng trỏ một chỗ."""
    model.eval()
    boxes, logits = model(to_tensor(image, model.size)[None].to(device))
    found = []
    for q, (box, score) in enumerate(zip(boxes[0].tolist(), logits[0].sigmoid().tolist())):
        label = model.labels[q // model.queries]
        if score < (model.thresholds.get(label, 0.5) if threshold is None else threshold):
            continue
        cx, cy, w, h = box
        found.append({"label": label, "score": round(score, 3),
                      "box": [round((cx - w / 2) * image.width, 1), round((cy - h / 2) * image.height, 1),
                              round((cx + w / 2) * image.width, 1), round((cy + h / 2) * image.height, 1)]})
    out: list[dict] = []
    for item in sorted(found, key=lambda b: -b["score"]):
        if not any(o["label"] == item["label"] and iou(o["box"], item["box"]) > 0.5 for o in out):
            out.append(item)
    return out


def load(path, device: str = "cpu", backbone_weights: str | None = None) -> SignNet:
    """Model đã lưu bằng scripts.train_signzone: trạng thái cùng dim, layers, levels, size, queries, labels, thresholds
    (model trước v5 không ghi labels thì có sáu loại LABELS_V1)."""
    saved = torch.load(path, map_location="cpu", weights_only=True)
    model = SignNet(saved["dim"], saved["layers"], backbone_weights=backbone_weights, levels=saved.get("levels", 1),
                    size=tuple(saved.get("size", (WIDTH, HEIGHT))), queries=saved.get("queries", QUERIES),
                    labels=tuple(saved.get("labels") or LABELS_V1))
    model.load_state_dict(saved["state"])
    model.thresholds = dict(saved.get("thresholds") or {})
    return model.to(device)


def count_parameters(params) -> int:
    return sum(math.prod(p.shape) for p in params)
