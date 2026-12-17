"""Train model tìm vùng ký (trat.signnet, issue #29) trên nhãn của scripts.sign_labels.

    python -m scripts.train_signzone datasets/signzone model/signzone/<tên>.pt --device cuda:0 [--freeze] [--epochs 40]
    python -m scripts.train_signzone <nhãn ký số> <nhãn mẫu biểu>*2 <ra>.pt --init model/signzone/zones.pt --freeze --variants 0.3

Train trên split train, chọn epoch tốt nhất theo tỉ lệ khung trúng trên split val (cùng cách tính với
scripts.bench_signzone). Trang có lớp text được làm thêm bản giả lập scan (trat.scan) với xác suất 0,5; mọi trang được
co giãn, dịch nhẹ; --variants P đổi trang thành ảnh thu nhỏ, ảnh JPEG độ phân giải thấp hay ảnh chụp nghiêng
(trat.scan.user_variant) với xác suất P. Nhiều thư mục nhãn thì gộp lại; "<thư mục>*N" lặp trang train của thư mục đó N
lần; cùng docid, trang, variant ở nhiều thư mục thì dòng của thư mục sau thay dòng trước. --init chạy tiếp từ một model
đã train (giữ cỡ ảnh, số tầng của nó); --queries lớn hơn số query của model đó thì query mới chép từ query cũ cùng loại
cộng nhiễu nhỏ. --freeze giữ nguyên ConvNeXt-Tiny, chỉ train đầu DETR. Train xong, ngưỡng từng loại khung chọn trên val
(khung trúng trừ khung báo nhầm lớn nhất) rồi ghi vào model. Trọng số ConvNeXt-Tiny (ảnh ImageNet của torchvision) nằm ở model/torch/; chưa có thì tải một lần. Bên cạnh
tệp model có <tên>.pt.json ghi tham số, dữ liệu, điểm.
"""
import argparse
import json
import random
import time
from pathlib import Path

import torch
from PIL import Image
from torch.utils.data import DataLoader, Dataset

from trat.scan import VARIANTS, move_box, scan_like, user_variant
from trat.signnet import QUERIES, SignNet, count_parameters, loss, predict, to_tensor
from trat.signzone import LABELS, LABELS_V1, MM, SLOTS

BACKBONE_URL = "https://download.pytorch.org/models/convnext_tiny-983f1562.pth"
BACKBONE = Path("model/torch/convnext_tiny-983f1562.pth")
MARGIN = {"sign": 5, "seal": 5, "number": 3, "date": 3, "initial": 5, "ref": 3, "seam": 5, "mark": 5, "day": 2,
          "month": 2, "year": 2, "place": 2, "symbol": 2}
# trang mang "slots": true đã được khoanh tay chỗ trống ngày, tháng, năm, địa danh, ký hiệu (issue #54); trang khác chưa
# ai khoanh các loại đó nên loss và điểm val bỏ qua chúng
UNKNOWN = {LABELS.index(label) for label in SLOTS}


def read_rows(root: Path, name: str) -> list[dict]:
    path = root / name
    if not path.exists():
        return []
    return [json.loads(l) for l in path.read_text(encoding="utf-8").splitlines() if l.strip()]


def jitter(image: Image.Image, boxes: list[dict], rng: random.Random) -> tuple[Image.Image, list[dict]]:
    """Co giãn 0,92-1,05 lần và dịch tối đa 3% trang trên nền trắng, khung đáp án dời theo."""
    s = rng.uniform(0.92, 1.05)
    dx, dy = rng.uniform(-0.03, 0.03) * image.width, rng.uniform(-0.03, 0.03) * image.height
    size = (int(image.width * s), int(image.height * s))
    canvas = Image.new("RGB", image.size, "white")
    canvas.paste(image.resize(size, Image.BILINEAR), (int(dx), int(dy)))
    moved = [{**b, "box": [b["box"][0] * s + int(dx), b["box"][1] * s + int(dy), b["box"][2] * s + int(dx),
                            b["box"][3] * s + int(dy)]} for b in boxes]
    return canvas, moved


class Pages(Dataset):
    def __init__(self, rows: list[dict], train: bool, size: tuple[int, int], variants: float = 0.0):
        self.rows, self.train, self.size, self.variants = rows, train, size, variants

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, i):
        row = self.rows[i]
        image = Image.open(Path(row["root"]) / row["image"]).convert("RGB")
        boxes = row["boxes"]
        if self.train:
            rng = random.Random()
            if row["text"] and rng.random() < 0.5:
                image = scan_like(image, rng.randrange(1 << 30))
            image, boxes = jitter(image, boxes, rng)
            if rng.random() < self.variants:
                image, move = user_variant(image, rng.choice(VARIANTS), rng)
                boxes = [{**b, "box": move_box(b["box"], move)} for b in boxes]
        w, h = image.size
        target = []
        for b in boxes:
            x0, y0, x1, y1 = (min(max(v, 0), m) for v, m in zip(b["box"], (w, h, w, h)))
            if x1 - x0 > 2 and y1 - y0 > 2:
                target.append((LABELS.index(b["label"]), [(x0 + x1) / 2 / w, (y0 + y1) / 2 / h, (x1 - x0) / w, (y1 - y0) / h]))
        unknown = set() if row.get("slots") else set(UNKNOWN)
        # "skip": ["seal"] nghĩa là trang có vết không chắc là con dấu, nên loss bỏ qua loại đó thay vì học trang này
        # không có con dấu nào
        unknown |= {LABELS.index(label) for label in row.get("skip") or [] if label in LABELS}
        return to_tensor(image, self.size), target, unknown


def collate(batch):
    return torch.stack([x for x, _, _ in batch]), [t for _, t, _ in batch], [u for _, _, u in batch]


def near(p: list[float], box: list[float], m: float) -> bool:
    cx, cy = (p[0] + p[2]) / 2, (p[1] + p[3]) / 2
    return box[0] - m <= cx <= box[2] + m and box[1] - m <= cy <= box[3] + m


def count(got: list[dict], row: dict, stats: dict) -> None:
    """Cộng vào stats[label] = [khung đáp án trúng, khung đáp án, khung đoán báo nhầm] của một trang."""
    for label in LABELS:
        if label in SLOTS and not row.get("slots"):
            continue
        if label in (row.get("skip") or []):  # loại người soát không chắc thì không tính điểm trên trang này
            continue
        want = [b["box"] for b in row["boxes"] if b["label"] == label]
        have = [b["box"] for b in got if b["label"] == label]
        m = MARGIN[label] * MM
        stats[label][0] += sum(any(near(p, box, m) for p in have) for box in want)
        stats[label][1] += len(want)
        stats[label][2] += sum(not any(near(p, box, m) for box in want) for p in have)


def hit_rate(model, rows: list[dict], device: str) -> dict:
    """Tỉ lệ khung đáp án có tâm khung đoán nằm trong nó (nới MARGIN mm), và số khung đoán báo nhầm, theo từng loại, ở
    ngưỡng 0,5."""
    stats = {label: [0, 0, 0] for label in LABELS}
    for row in rows:
        count(predict(model, Image.open(Path(row["root"]) / row["image"]).convert("RGB"), device), row, stats)
    return stats


def pick_thresholds(model, rows: list[dict], device: str) -> tuple[dict, dict]:
    """Ngưỡng từng loại trên val: lấy ngưỡng có khung trúng trừ khung báo nhầm lớn nhất, hoà thì ngưỡng gần 0,5 hơn; loại
    val không có khung đáp án nào thì giữ 0,5. Trả ngưỡng và điểm của từng loại ở ngưỡng đó."""
    grid = [round(0.05 * k, 2) for k in range(2, 19)]
    stats = {t: {label: [0, 0, 0] for label in LABELS} for t in grid}
    for row in rows:
        got = predict(model, Image.open(Path(row["root"]) / row["image"]).convert("RGB"), device, threshold=grid[0])
        for t in grid:
            count([b for b in got if b["score"] >= t], row, stats[t])
    chosen, scores = {}, {}
    for label in LABELS:
        if not stats[0.5][label][1]:
            chosen[label], scores[label] = 0.5, stats[0.5][label]
            continue
        best = max(grid, key=lambda t: (stats[t][label][0] - stats[t][label][2], -abs(t - 0.5)))
        chosen[label], scores[label] = best, stats[best][label]
    return chosen, scores


def grow_queries(state: dict, old: int, new: int, labels: int, rng: torch.Generator) -> dict:
    """Trạng thái model old query mỗi loại thành new query: query thêm vào chép lần lượt từ query cũ cùng loại, cộng nhiễu
    nhỏ để Hungarian matching tách chúng ra."""
    weight = state["query.weight"]
    rows = []
    for label in range(labels):
        block = weight[label * old:(label + 1) * old]
        extra = [block[k % old] + 0.02 * weight.std() * torch.randn(weight.shape[1], generator=rng)
                 for k in range(new - old)]
        rows.append(torch.cat([block, torch.stack(extra)]) if extra else block)
    return {**state, "query.weight": torch.cat(rows)}


# loại mới chép khối query của loại gần nhất về vị trí, hình dạng: dấu giáp lai là nửa con dấu, dấu khẩn cũng là vết
# mực đỏ; chỗ trống ngày, tháng, năm, địa danh nằm trên dòng ngày, ký hiệu nằm trên dòng số
SOURCE = {"seam": "seal", "mark": "seal", "day": "date", "month": "date", "year": "date", "place": "date",
          "symbol": "number"}


def grow_labels(state: dict, old: tuple[str, ...], queries: int, rng: torch.Generator) -> dict:
    """Trạng thái model có các loại old thành model đủ LABELS: khối query của loại mới chép từ khối query của loại
    SOURCE, cộng nhiễu nhỏ."""
    weight = state["query.weight"]
    extra = []
    for label in LABELS[len(old):]:
        k = old.index(SOURCE[label])
        block = weight[k * queries:(k + 1) * queries]
        extra.append(block + 0.02 * weight.std() * torch.randn(block.shape, generator=rng))
    return {**state, "query.weight": torch.cat([weight, *extra])}


def save(model, args, size) -> None:
    torch.save({"state": model.state_dict(), "dim": args.dim, "layers": args.layers, "levels": args.levels,
                "size": list(size), "queries": args.queries, "labels": list(LABELS),
                "thresholds": dict(model.thresholds)}, args.out)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", nargs="+", help="thư mục nhãn, \"<thư mục>*N\" để lặp trang train N lần")
    parser.add_argument("out", type=Path)
    parser.add_argument("--init", type=Path, help="chạy tiếp từ model này")
    parser.add_argument("--variants", type=float, default=0.0, help="xác suất đổi trang thành ảnh người dùng tải lên")
    parser.add_argument("--device", default="cuda:0")
    parser.add_argument("--epochs", type=int, default=40)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--lr", type=float, default=2e-4)
    parser.add_argument("--backbone-lr", type=float, default=2e-5)
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--dim", type=int, default=128)
    parser.add_argument("--layers", type=int, default=2)
    parser.add_argument("--levels", type=int, default=1, help="2: đọc thêm đặc trưng bước 16 điểm ảnh")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--size", default="640x896", help="cỡ ảnh đưa vào model, rộng x cao")
    parser.add_argument("--queries", type=int, help="số query mỗi loại khung (mặc định của --init, không có thì 2)")
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    if not BACKBONE.exists():
        BACKBONE.parent.mkdir(parents=True, exist_ok=True)
        torch.hub.download_url_to_file(BACKBONE_URL, str(BACKBONE))
    # "skip": true thì bỏ hẳn trang; "skip": ["seal"] thì giữ trang mà loss và điểm val bỏ qua loại đó, vì query của loại
    # ấy sẽ học sai là trang không có khung nào
    # cùng docid, trang, variant ở nhiều thư mục thì lấy dòng của thư mục sau: nhãn trang đã ký (scripts.sign_signed) thay
    # dòng scan cũ chỉ có ô số, ô ngày dù trên ảnh vẫn còn chữ ký tay
    parts = []
    for spec in args.data:
        folder, _, times = spec.partition("*")
        rows = [{**r, "root": folder} for r in read_rows(Path(folder), "labels.jsonl")
                + read_rows(Path(folder), "negatives.jsonl") if r.get("skip") is not True]
        parts.append((rows, int(times or 1)))
    key = lambda r: (r.get("docid"), r.get("page"), r.get("variant", ""))
    train, val = [], []
    for i, (rows, times) in enumerate(parts):
        later = {key(r) for rows_, _ in parts[i + 1:] for r in rows_ if r.get("docid")}
        rows = [r for r in rows if not r.get("docid") or key(r) not in later]
        train += [r for r in rows if r["split"] == "train"] * times
        val += [r for r in rows if r["split"] == "val"]
    size = tuple(int(v) for v in args.size.split("x"))
    start = torch.load(args.init, map_location="cpu", weights_only=False) if args.init else None
    old_queries = start.get("queries", QUERIES) if start else QUERIES
    args.queries = args.queries or old_queries
    if start:
        args.dim, args.layers, args.levels, size = start["dim"], start["layers"], start["levels"], tuple(start["size"])
    model = SignNet(args.dim, args.layers, backbone_weights=str(BACKBONE), levels=args.levels, size=size,
                    queries=args.queries)
    if start:
        state = start["state"]
        old_labels = tuple(start.get("labels") or LABELS_V1)
        if LABELS[:len(old_labels)] != old_labels:
            raise SystemExit(f"loại khung của model gốc {old_labels} không phải phần đầu của {LABELS}")
        if args.queries > old_queries:
            state = grow_queries(state, old_queries, args.queries, len(old_labels), torch.Generator().manual_seed(0))
        elif args.queries < old_queries:
            raise SystemExit(f"--queries {args.queries} nhỏ hơn số query của model gốc ({old_queries})")
        if len(old_labels) < len(LABELS):
            state = grow_labels(state, old_labels, args.queries, torch.Generator().manual_seed(1))
        model.load_state_dict(state)
    model = model.to(args.device)
    groups = [{"params": model.head_parameters(), "lr": args.lr}]
    if args.freeze:
        for p in model.features.parameters():
            p.requires_grad = False
    else:
        groups.append({"params": list(model.features.parameters()), "lr": args.backbone_lr})
    trainable = count_parameters(p for g in groups for p in g["params"])
    print(f"train {len(train)} trang, val {len(val)} trang, tham số train {trainable:,}", flush=True)
    optimizer = torch.optim.AdamW(groups, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, args.epochs)
    loader = DataLoader(Pages(train, True, size, args.variants), args.batch, shuffle=True, num_workers=args.workers,
                        collate_fn=collate, persistent_workers=args.workers > 0)
    scaler = torch.amp.GradScaler()
    best, history = -1.0, []
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if start:  # mốc để model chạy tiếp chỉ thay khi val tốt hơn model gốc
        stats = hit_rate(model, val, args.device)
        best = sum(s[0] for s in stats.values()) / max(sum(s[1] for s in stats.values()), 1)
        print(f"model gốc: val trúng {best:.1%} "
              + ", ".join(f"{k} {v[0]}/{v[1]} nhầm {v[2]}" for k, v in stats.items() if v[1] or v[2]), flush=True)
        save(model, args, size)
    for epoch in range(1, args.epochs + 1):
        model.train()
        if args.freeze:
            model.features.eval()
        start, total, steps = time.time(), 0.0, 0
        for x, targets, unknown in loader:
            with torch.autocast("cuda", dtype=torch.float16, enabled=args.device.startswith("cuda")):
                boxes, logits = model(x.to(args.device))
            value = loss(boxes.float(), logits.float(), targets, args.queries, len(LABELS), unknown)
            optimizer.zero_grad()
            scaler.scale(value).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 0.1)
            scaler.step(optimizer)
            scaler.update()
            total, steps = total + value.item(), steps + 1
        scheduler.step()
        stats = hit_rate(model, val, args.device)
        rate = sum(s[0] for s in stats.values()) / max(sum(s[1] for s in stats.values()), 1)
        history.append({"epoch": epoch, "loss": round(total / max(steps, 1), 4), "val_hit": round(rate, 4),
                        "val": {k: v for k, v in stats.items() if v[1] or v[2]}})
        print(f"epoch {epoch}: loss {total / max(steps, 1):.4f}, val trúng {rate:.1%} "
              + ", ".join(f"{k} {v[0]}/{v[1]} nhầm {v[2]}" for k, v in stats.items() if v[1] or v[2])
              + f", {time.time() - start:.0f} s", flush=True)
        if rate > best:
            best = rate
            save(model, args, size)
    # ngưỡng từng loại chọn trên val cho epoch tốt nhất, ghi kèm vào model
    final = torch.load(args.out, map_location="cpu", weights_only=False)
    model.load_state_dict(final["state"])
    thresholds, at = pick_thresholds(model, val, args.device)
    model.thresholds = thresholds
    save(model, args, size)
    print("ngưỡng chọn trên val: " + ", ".join(f"{k} {thresholds[k]} ({v[0]}/{v[1]} nhầm {v[2]})"
                                             for k, v in at.items() if v[1] or v[2]), flush=True)
    info = {"args": {k: str(v) for k, v in vars(args).items()}, "train_pages": len(train), "val_pages": len(val),
            "trainable": trainable, "best_val_hit": best, "history": history, "thresholds": thresholds,
            "val_at_thresholds": at}
    Path(str(args.out) + ".json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
