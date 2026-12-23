"""Train model đọc dòng cỡ nhỏ (trat/litereader.py) trên các dòng đã gắn nhãn dùng để train VietOCR.

<dữ liệu> có train.bin, train.tsv, val.bin, val.tsv: ảnh JPEG xám cao 40 px nối liền nhau, và mỗi dòng tsv là số byte, bề rộng,
nhãn. Ảnh được làm xấu ngẫu nhiên trên GPU: co giãn ngang, xê dịch, đổi độ đậm, làm mờ, thêm hạt. Tệp này không import gì của repo
ngoài trat/litereader.py đặt cạnh nó, để chạy được trên Kaggle.

    python -m scripts.train_lite <dữ liệu> <thư mục ra> --epochs 14
"""
import argparse
import collections
import json
import random
import sys
import time
from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F

try:
    from trat.litereader import HEIGHT, MAX_WIDTH, LiteNet
except ImportError:
    sys.path.insert(0, str(Path(__file__).parent))
    from litereader import HEIGHT, MAX_WIDTH, LiteNet


def load(folder: Path, name: str) -> list[tuple]:
    """Mỗi dòng: tệp .bin, chỗ bắt đầu, số byte, bề rộng, chữ. Ảnh để nguyên trong tệp, tiến trình đọc dữ liệu tự mở, vì trên Windows
    không gửi được khối dữ liệu vài GB sang tiến trình con."""
    rows, at, file = [], 0, str(folder / f"{name}.bin")
    for line in (folder / f"{name}.tsv").open(encoding="utf-8"):
        size, width, text = line.rstrip("\n").split("\t", 2)
        rows.append((file, at, int(size), int(width), " ".join(text.split())))
        at += int(size)
    return rows


class Lines(torch.utils.data.Dataset):
    """Mỗi phần tử là một mẻ dòng rộng gần bằng nhau, đã đệm trắng cho bằng."""

    def __init__(self, rows, index: dict, batch: int, train: bool):
        self.files, self.rows, self.index, self.batch, self.train = {}, rows, index, batch, train
        self.shuffle(0)

    def shuffle(self, seed: int) -> None:
        rng = random.Random(seed)
        order = sorted(range(len(self.rows)), key=lambda i: self.rows[i][3] * (rng.uniform(0.85, 1.15) if self.train else 1))
        self.groups = [order[i:i + self.batch] for i in range(0, len(order), self.batch)]
        if self.train:
            rng.shuffle(self.groups)

    def __len__(self):
        return len(self.groups)

    def __getitem__(self, k):
        import cv2
        images, targets = [], []
        for i in self.groups[k]:
            file, at, size, _, text = self.rows[i]
            if file not in self.files:
                self.files[file] = np.memmap(file, dtype=np.uint8, mode="r")
            im = cv2.imdecode(np.asarray(self.files[file][at:at + size]), cv2.IMREAD_GRAYSCALE)
            h, w = im.shape
            if self.train:
                top, bottom = random.randint(0, 3), random.randint(0, 3)
                im = im[top:h - bottom] if random.random() < 0.6 else cv2.copyMakeBorder(im, top, bottom, random.randint(0, 6), random.randint(0, 6), cv2.BORDER_REPLICATE)
                w = im.shape[1] * h / im.shape[0] * random.uniform(0.85, 1.18)
                if random.random() < 0.25:  # ảnh nhỏ bị phóng lên
                    s = random.uniform(0.4, 0.8)
                    im = cv2.resize(im, None, fx=s, fy=s, interpolation=cv2.INTER_AREA)
            width = min(MAX_WIDTH, max(16, round(w * HEIGHT / h)))
            im = cv2.resize(im, ((width + 3) // 4 * 4, HEIGHT), interpolation=cv2.INTER_LINEAR if self.train and random.random() < 0.5 else cv2.INTER_AREA)
            images.append(im)
            targets.append([self.index[c] for c in text if c in self.index])
        # làm tròn lên bội của 64 để có ít cỡ ảnh khác nhau, cudnn khỏi chuẩn bị lại cho từng lô
        width = (max(im.shape[1] for im in images) + 63) // 64 * 64
        x = np.full((len(images), 1, HEIGHT, width), 255, np.uint8)
        for j, im in enumerate(images):
            x[j, 0, :, :im.shape[1]] = im
        return (torch.from_numpy(x), torch.tensor([im.shape[1] // 4 for im in images]), torch.tensor([c for t in targets for c in t]),
                torch.tensor([len(t) for t in targets]), [self.rows[i][4] for i in self.groups[k]])


def spoil(x):
    """Làm xấu ảnh trên GPU: đậm nhạt, đảo sáng tối, mờ, hạt."""
    n = x.shape[0]
    u = lambda a, b: torch.empty(n, 1, 1, 1, device=x.device).uniform_(a, b)
    x = x * u(0.55, 1.1) + u(-0.25, 0.25)
    blur = F.avg_pool2d(F.pad(x, (1, 1, 1, 1), mode="replicate"), 3, 1)
    x = torch.where(u(0, 1) < 0.3, blur, x)
    x = torch.where(u(0, 1) < 0.05, -x, x)
    return (x + torch.randn_like(x) * u(0, 0.14)).clamp(-1, 1)


def distance(a: str, b: str) -> int:
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        prev, row[0] = row[0], i
        for j, y in enumerate(b, 1):
            prev, row[j] = row[j], min(row[j] + 1, row[j - 1] + 1, prev + (x != y))
    return row[-1]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--more", type=Path, nargs="*", default=[], help="bộ dòng trộn thêm vào phần train, mỗi bộ là đường dẫn bỏ đuôi .bin, .tsv")
    parser.add_argument("--take", type=int, help="chỉ lấy ngẫu nhiên chừng này dòng của phần train chính, dùng khi dạy thêm vài loại dòng mới")
    parser.add_argument("--init", type=Path, help="lite.pt để học tiếp thay cho bắt đầu từ đầu")
    parser.add_argument("--wide", action="store_true", help="bản lớn hơn, tính nhiều hơn khoảng hai lần rưỡi")
    parser.add_argument("--epochs", type=int, default=14)
    parser.add_argument("--batch", type=int, default=192)
    parser.add_argument("--lr", type=float, default=1.2e-3)
    parser.add_argument("--hours", type=float, default=4.0, help="dừng khi hết giờ, bản lưu gần nhất vẫn dùng được")
    parser.add_argument("--workers", type=int, default=4)
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    # T4 trên Kaggle thì channels_last nhanh hơn; RTX 4050 trên Windows thì ngược lại, chậm gấp ba, và benchmark mất chục giây mỗi cỡ ảnh
    linux = sys.platform != "win32"
    layout = torch.channels_last if linux else torch.contiguous_format
    torch.backends.cudnn.benchmark = linux
    rows, val_rows = load(args.data, "train"), load(args.data, "val")
    if args.take:
        rows = random.Random(1).sample(rows, args.take)
    for path in args.more:  # dòng tự sinh: email, số điện thoại quốc tế, tên nước ngoài, ký tự hiếm (scripts/synth_lines.py)
        rows += load(path.parent, path.name)
    start = torch.load(args.init, map_location="cpu", weights_only=True) if args.init else None
    shape = start.get("shape", {}) if start else {"widths": [40, 80, 160, 256], "blocks": [2, 3, 4, 2], "layers": 3} if args.wide else {}
    seen = collections.Counter(c for r in rows for c in r[4])
    chars = "".join(sorted(c for c, n in seen.items() if n >= 8))
    if start:
        chars = start["chars"]
    index = {c: i + 1 for i, c in enumerate(chars)}
    rows = [r for r in rows if len(r[4]) * 4 <= min(MAX_WIDTH, r[3] * HEIGHT / 40) * 1.6]  # nhãn dài hơn số bước thì CTC không học được
    print(len(rows), "dòng train,", len(chars), "ký tự", flush=True)
    train, val = Lines(rows, index, args.batch, True), Lines(val_rows, index, 64, False)
    net = LiteNet(len(chars), **shape)
    if start:
        net.load_state_dict({k: v.float() if v.is_floating_point() else v for k, v in start["state"].items()})
    net = net.cuda().to(memory_format=layout)
    ema = {k: v.detach().clone().float() if v.is_floating_point() else v.clone() for k, v in net.state_dict().items()}
    opt = torch.optim.AdamW(net.parameters(), lr=args.lr, weight_decay=0.02)
    steps = len(train) * args.epochs
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, args.lr, total_steps=steps + 1, pct_start=0.05, div_factor=20, final_div_factor=200)
    scaler, started, step = torch.amp.GradScaler("cuda"), time.time(), 0
    for epoch in range(1, args.epochs + 1):
        train.shuffle(epoch)
        net.train()
        total = 0.0
        for x, lengths, y, ylen, _ in torch.utils.data.DataLoader(train, batch_size=None, shuffle=False, num_workers=args.workers, prefetch_factor=8, pin_memory=True):
            x = spoil(x.cuda(non_blocking=True).float() / 127.5 - 1).to(memory_format=layout)
            mask = torch.arange(x.shape[-1] // 4)[None] >= lengths[:, None]
            with torch.autocast("cuda", dtype=torch.float16):
                logits = net(x, mask.cuda())
            loss = F.ctc_loss(logits.float().log_softmax(-1).transpose(0, 1), y.cuda(), lengths.cuda(), ylen.cuda(), zero_infinity=True)
            scaler.scale(loss).backward()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(), 5.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad()
            plan.step()
            step += 1
            total += loss.item() if step % 20 == 0 else 0
            decay = min(0.9995, step / (step + 200))
            with torch.no_grad():
                for k, v in net.state_dict().items():
                    if v.is_floating_point():
                        ema[k].lerp_(v.float(), 1 - decay)
                    else:
                        ema[k].copy_(v)
            if step % 500 == 0:
                print(json.dumps({"step": step, "of": steps, "minutes": round((time.time() - started) / 60, 1)}), flush=True)
        keep = {k: v.clone() for k, v in net.state_dict().items()}
        net.load_state_dict(ema)
        net.eval()
        exact = wrong = letters = n = 0
        with torch.inference_mode():
            for x, lengths, _, _, texts in torch.utils.data.DataLoader(val, batch_size=None, num_workers=2):
                mask = torch.arange(x.shape[-1] // 4)[None] >= lengths[:, None]
                ids = net((x.cuda().float() / 127.5 - 1).to(memory_format=layout), mask.cuda()).argmax(-1).cpu()
                for row, m, text in zip(ids, lengths, texts):
                    row = row[:m].tolist()
                    got = " ".join("".join(chars[i - 1] for k, i in enumerate(row) if i and (k == 0 or row[k - 1] != i)).split())
                    exact, wrong, letters, n = exact + (got == text), wrong + distance(got, text), letters + len(text), n + 1
        torch.save({"state": {k: v.half() if v.is_floating_point() else v for k, v in ema.items()}, "chars": chars, "shape": shape}, args.out / "lite.pt")
        net.load_state_dict(keep)
        print(json.dumps({"epoch": epoch, "loss": round(total / max(1, len(train) // 20), 4), "val_exact": round(exact / n, 4), "val_cer": round(wrong / letters, 5),
                          "minutes": round((time.time() - started) / 60, 1)}), flush=True)
        if time.time() - started > args.hours * 3600:
            break


if __name__ == "__main__":
    main()
