"""Fine-tune VietOCR trên GPU, từ data/train.txt và data/val.txt.

    python -m scripts.finetune --iters 600

Model tốt nhất trên tập val được ghi ra model/vietocr/finetuned.pth, nhật ký train ở model/vietocr/finetuned.log.
Chạy thử nghiệm khác thì đổi dữ liệu và chỗ ghi để khỏi đè bản đang có:

    python -m scripts.finetune --root . --train experiments/lists/mix_train.txt --val experiments/lists/mix_val.txt
                       --export model/vietocr/mix.pth --name mix --iters 1500

Trên GPU thuê (Kaggle, Colab, Lightning AI) phiên có thể bị cắt, nên thêm --ckpt để lưu checkpoint định kỳ và chạy tiếp
từ đó; --hub-repo đẩy checkpoint lên Hugging Face để phiên sau ở nền tảng khác kéo về (issue #33, trat/checkpoint.py).
--init bắt đầu từ một bản fine-tune có sẵn thay cho weights gốc.
"""
import argparse
import math
import os
import random
import shutil
import sys
import time
from pathlib import Path

import lmdb
import torch

# VietOCR gom ảnh vào LMDB và xin sẵn 1 TB; trên Windows có thể bị cấp phát thật, nên hạ xuống 1 GB. Linux chỉ giữ chỗ
# ảo, còn bộ trộn ảnh viết tay với danh sách v5 (hơn 100.000 dòng) vượt 1 GB, nên trên Linux cho 64 GB.
# Bộ trộn lớn chạy trên Windows thì đặt TRAT_LMDB_GB để nới mức ấy, vì vượt mức là LMDB báo MDB_MAP_FULL giữa chừng.
original_open = lmdb.open
WIN_MAP_GB = int(os.environ.get("TRAT_LMDB_GB", "1"))


def open_with_small_map(*args, **kwargs):
    if "map_size" in kwargs:
        kwargs["map_size"] = WIN_MAP_GB * 1024 ** 3 if sys.platform == "win32" else 64 * 1024 ** 3
    return original_open(*args, **kwargs)


lmdb.open = open_with_small_map

from torch.utils.data import DataLoader  # noqa: E402
from vietocr.loader.dataloader import Collator, OCRDataset  # noqa: E402  phải nạp sau khi thay lmdb.open
from vietocr.model.trainer import Trainer  # noqa: E402

from trat import checkpoint  # noqa: E402
from trat.recognizer import load_config  # noqa: E402


class SameWidthBatches:
    """Gom ảnh cùng bề rộng vào một batch. Bản của VietOCR bỏ mọi batch không đủ ảnh, nên tập nhỏ gần như mất hết."""

    def __init__(self, dataset, batch_size):
        self.buckets, self.batch_size = list(dataset.cluster_indices.values()), batch_size

    def __iter__(self):
        batches = []
        for indices in self.buckets:
            random.shuffle(indices)
            batches += [indices[i:i + self.batch_size] for i in range(0, len(indices), self.batch_size)]
        random.shuffle(batches)
        return iter(batches)

    def __len__(self):
        return sum(math.ceil(len(indices) / self.batch_size) for indices in self.buckets)


class SmallDataTrainer(Trainer):
    def data_gen(self, lmdb_path, data_root, annotation, masked_language_model=True, transform=None):
        size = self.config["dataset"]
        dataset = OCRDataset(lmdb_path=lmdb_path, root_dir=data_root, annotation_path=annotation, vocab=self.vocab,
                             transform=transform, image_height=size["image_height"],
                             image_min_width=size["image_min_width"], image_max_width=size["image_max_width"])
        return DataLoader(dataset, batch_sampler=SameWidthBatches(dataset, self.batch_size),
                          collate_fn=Collator(masked_language_model))

    def run(self, ckpt: Path | None, save_every: int, hub_repo: str | None, deadline: float | None) -> int:
        """Vòng train của VietOCR, thêm checkpoint. Trả 3 khi dừng vì hết giờ phiên, 0 khi chạy đủ số bước."""
        best = 0.0
        export = Path(self.export_weights)
        if ckpt:
            if hub_repo and not (ckpt / "last" / "state.pt").exists():
                checkpoint.pull(ckpt, hub_repo)
            state = checkpoint.load(ckpt)
            if state:
                self.model.load_state_dict(torch.load(state["folder"] / "model.pth", map_location=self.device))
                self.optimizer.load_state_dict(state["optimizer"])
                self.scheduler.load_state_dict(state["scheduler"])
                self.iter, best = state["iter"], state["best"]
                if (state["folder"] / "best.pth").exists() and not export.exists():
                    shutil.copy(state["folder"] / "best.pth", export)
                print(f"chạy tiếp từ bước {self.iter}, lưu ở {state['platform']} ({state['gpu']}), acc tốt nhất {best:.4f}",
                      flush=True)

        def write_weights(folder: Path) -> None:
            torch.save(self.model.state_dict(), folder / "model.pth")
            if export.exists():
                shutil.copy(export, folder / "best.pth")

        data_iter, total = iter(self.train_gen), 0.0
        while self.iter < self.num_iters:
            self.iter += 1
            try:
                batch = next(data_iter)
            except StopIteration:
                data_iter = iter(self.train_gen)
                batch = next(data_iter)
            total += self.step(batch)
            if self.iter % self.print_every == 0:
                info = f"iter: {self.iter:06d} - train loss: {total / self.print_every:.3f} - lr: " \
                       f"{self.optimizer.param_groups[0]['lr']:.2e}"
                print(info, flush=True)
                self.logger.log(info)
                total = 0.0
            if self.valid_annotation and self.iter % self.valid_every == 0:
                val_loss = self.validate()
                acc_full, acc_char = self.precision(self.metrics)
                info = f"iter: {self.iter:06d} - valid loss: {val_loss:.3f} - acc full seq: {acc_full:.4f} - " \
                       f"acc per char: {acc_char:.4f}"
                print(info, flush=True)
                self.logger.log(info)
                if acc_full > best:
                    self.save_weights(str(export))
                    best = acc_full
            stop = deadline is not None and time.time() > deadline
            if ckpt and (self.iter % save_every == 0 or stop or self.iter == self.num_iters):
                checkpoint.save(ckpt, {"iter": self.iter, "best": best, "optimizer": self.optimizer.state_dict(),
                                       "scheduler": self.scheduler.state_dict()}, write_weights)
                if hub_repo:
                    checkpoint.push(ckpt, hub_repo)
            if stop:
                print(f"hết giờ phiên ở bước {self.iter}, chạy lại cùng lệnh để train tiếp", flush=True)
                return 3
        return 0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default="vgg_seq2seq")
    parser.add_argument("--iters", type=int, default=600)
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--root", default="data", help="thư mục gốc của đường dẫn ảnh trong tệp label")
    parser.add_argument("--train", default="train.txt")
    parser.add_argument("--val", default="val.txt")
    parser.add_argument("--export", default="model/vietocr/finetuned.pth")
    parser.add_argument("--name", default="lab", help="tên thư mục LMDB tạm: train_<name>, valid_<name>")
    parser.add_argument("--init", help="weights .pth để bắt đầu thay cho weights gốc của VietOCR")
    parser.add_argument("--valid-every", type=int, default=100)
    parser.add_argument("--ckpt", type=Path, help="thư mục checkpoint; có rồi thì chạy tiếp từ đó")
    parser.add_argument("--save-every", type=int, default=500)
    parser.add_argument("--hub-repo", help="repo private trên Hugging Face để cất checkpoint")
    parser.add_argument("--max-minutes", type=float, help="dừng gọn, lưu checkpoint rồi thoát mã 3 sau bấy nhiêu phút")
    parser.add_argument("--augment", choices=["vietocr", "ugly"], default="vietocr",
                        help="ugly: làm xấu ảnh theo trat.augment (chụp mờ, JPEG, bóng tay...) thay cho bộ mặc định")
    args = parser.parse_args()
    if not torch.cuda.is_available():
        raise SystemExit("PyTorch không thấy GPU, xem lại bước cài torch bản cu126")

    # LMDB cũ giữ ảnh của lần trước, xoá để lần này đọc lại data/
    for folder in (f"train_{args.name}", f"valid_{args.name}"):
        shutil.rmtree(folder, ignore_errors=True)
    export = Path(args.export)
    export.parent.mkdir(parents=True, exist_ok=True)

    config = load_config(args.config)
    config["cnn"]["pretrained"] = False
    config["device"] = "cuda:0"
    config["dataset"].update(name=args.name, data_root=args.root, train_annotation=args.train, valid_annotation=args.val)
    config["trainer"].update(iters=args.iters, batch_size=args.batch_size, print_every=50, valid_every=args.valid_every,
                             metrics=None, export=str(export), log=str(export.with_suffix(".log")))
    # lr nhỏ vì model đã biết đọc, chỉ cần chỉnh thêm; lr mặc định 1e-3 dành cho train từ đầu
    config["optimizer"].update(max_lr=args.lr)

    deadline = time.time() + args.max_minutes * 60 if args.max_minutes else None
    if args.augment == "ugly":
        from trat.augment import UglyAug
        trainer = SmallDataTrainer(config, pretrained=True, augmentor=UglyAug())
    else:
        trainer = SmallDataTrainer(config, pretrained=True)
    if args.init:
        trainer.load_weights(args.init)
    code = trainer.run(args.ckpt, args.save_every, args.hub_repo, deadline)
    print(f"GPU dùng nhiều nhất {torch.cuda.max_memory_allocated() / 1024 ** 3:.1f} GB, nền tảng {checkpoint.where()} "
          f"({checkpoint.gpu_name()})")
    sys.exit(code)


if __name__ == "__main__":
    main()
