"""Fine-tune VietOCR trên GPU, từ data/train.txt và data/val.txt.

    python -m scripts.finetune --iters 600

Model tốt nhất trên tập val được ghi ra model/vietocr/finetuned.pth, nhật ký train ở model/vietocr/finetuned.log.
Chạy thử nghiệm khác thì đổi dữ liệu và chỗ ghi để khỏi đè bản đang có:

    python -m scripts.finetune --root . --train experiments/lists/mix_train.txt --val experiments/lists/mix_val.txt
                       --export model/vietocr/mix.pth --name mix --iters 1500
"""
import argparse
import math
import random
import shutil
from pathlib import Path

import lmdb
import torch

# VietOCR gom ảnh vào LMDB và xin sẵn 1 TB; trên Windows có thể bị cấp phát thật, nên hạ xuống 1 GB
original_open = lmdb.open


def open_with_small_map(*args, **kwargs):
    if "map_size" in kwargs:
        kwargs["map_size"] = 1024 ** 3
    return original_open(*args, **kwargs)


lmdb.open = open_with_small_map

from torch.utils.data import DataLoader  # noqa: E402
from vietocr.loader.dataloader import Collator, OCRDataset  # noqa: E402  phải nạp sau khi thay lmdb.open
from vietocr.model.trainer import Trainer  # noqa: E402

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
    config["trainer"].update(iters=args.iters, batch_size=args.batch_size, print_every=50, valid_every=100,
                             metrics=None, export=str(export), log=str(export.with_suffix(".log")))
    # lr nhỏ vì model đã biết đọc, chỉ cần chỉnh thêm; lr mặc định 1e-3 dành cho train từ đầu
    config["optimizer"].update(max_lr=args.lr)

    trainer = SmallDataTrainer(config, pretrained=True)
    trainer.train()
    print(f"GPU dùng nhiều nhất {torch.cuda.max_memory_allocated() / 1024 ** 3:.1f} GB")


if __name__ == "__main__":
    main()
