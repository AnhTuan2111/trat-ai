"""Fine-tune multilingual-e5-small để chấm độ gần giữa trích yếu và tên lĩnh vực (issue #17), rồi chấm trên tập test.

    python -m scripts.train_field datasets/docs/fields.jsonl --out model/field/field-e5-small-v1

Dữ liệu, cách chia train, calib, test và cách chấm ở trat/fieldeval.py. Mỗi batch là 32 trích yếu của tập train; danh
sách để so gồm tên đúng của chúng cộng --neg tên lấy ngẫu nhiên, và loss là cross entropy trên cosine chia --temp: model
học xếp tên đúng lên trên các tên khác, không học thuộc một danh sách cố định, nên dùng được cho danh sách lĩnh vực của
cơ quan mà model chưa gặp. Văn bản nhiều lĩnh vực thì các tên đúng còn lại bị che khỏi phần tên sai.

Ma trận embedding 250 nghìn token (96 triệu trong 118 triệu tham số) để nguyên: cập nhật nó trên CPU chậm, còn tên lĩnh
vực và trích yếu dùng các tiếng thông dụng mà model gốc đã biết.

Xong thì ghi <out>/report.json: các lĩnh vực, cỡ từng phần, điểm trên test, "min_cosine" (ngưỡng cho tỷ lệ xử lý đúng cao
nhất trên calib, phần giữ lại khỏi train) và "confidence" (bảng cosine ra độ tin cậy, cũng đo trên calib). Máy chủ đọc
hai mục này (server/provider.py).
"""
import argparse
import json
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

from trat import fieldeval
from trat.fieldmodel import PASSAGE, QUERY, TEMPLATE, FieldModel

BASE = "model/embed/intfloat__multilingual-e5-small"


def encode(model, tokenizer, texts: list[str], max_length: int, device: str):
    """Như FieldModel._encode nhưng giữ gradient: trung bình vector các token rồi chuẩn hoá."""
    enc = tokenizer(texts, padding=True, truncation=True, max_length=max_length, return_tensors="pt").to(device)
    hidden = model(**enc).last_hidden_state
    mask = enc["attention_mask"].unsqueeze(-1).float()
    return F.normalize((hidden * mask).sum(1) / mask.sum(1), dim=-1)


def train(args, rows: list[dict], labels: list[str]) -> float:
    started = time.time()
    tokenizer = AutoTokenizer.from_pretrained(args.base)
    model = AutoModel.from_pretrained(args.base).to(args.device).train()
    model.embeddings.word_embeddings.weight.requires_grad_(False)
    params = [p for p in model.parameters() if p.requires_grad]
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    steps = args.epochs * ((len(rows) + args.batch - 1) // args.batch)
    warmup = max(1, int(0.1 * steps))
    scheduler = torch.optim.lr_scheduler.LambdaLR(optimizer, lambda s: min(1.0, (s + 1) / warmup) * max(0.0, (steps - s) / steps))
    rng = random.Random(0)
    step, total = 0, 0.0
    for epoch in range(args.epochs):
        rng.shuffle(rows)
        for start in range(0, len(rows), args.batch):
            batch = rows[start:start + args.batch]
            gold = [rng.choice(r["fields"]) for r in batch]
            pool = sorted(set(gold) | set(rng.sample(labels, min(len(labels), args.neg))))
            queries = encode(model, tokenizer, [QUERY + r["summary"] for r in batch], 128, args.device)
            names = encode(model, tokenizer, [PASSAGE + TEMPLATE.format(n) for n in pool], 48, args.device)
            logits = queries @ names.T / args.temp
            # tên đúng khác của cùng văn bản không tính là tên sai
            hide = torch.tensor([[n in r["fields"] and n != g for n in pool] for r, g in zip(batch, gold)], device=args.device)
            logits = logits.masked_fill(hide, -1e4)
            target = torch.tensor([pool.index(g) for g in gold], device=args.device)
            loss = F.cross_entropy(logits, target)
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()
            scheduler.step()
            step += 1
            total += loss.item()
            if step % 20 == 0:
                print(f"epoch {epoch} step {step}/{steps} loss {total / 20:.3f} {time.time() - started:.0f}s", flush=True)
                total = 0.0
    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    return time.time() - started


def score(folder: Path, rows: list[dict], labels: list[str], device: str):
    """Cosine của mỗi văn bản với mọi lĩnh vực, tính bằng chính lớp FieldModel mà máy chủ dùng."""
    matrix = FieldModel(device).scores(folder, [r["summary"] for r in rows], labels)
    column = {label: j for j, label in enumerate(labels)}
    return lambda index, name: matrix[index][column[name]]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--epochs", type=int, default=2)
    parser.add_argument("--lr", type=float, default=3e-5)
    parser.add_argument("--batch", type=int, default=32)
    parser.add_argument("--neg", type=int, default=32, help="số tên sai lấy ngẫu nhiên cho mỗi batch")
    parser.add_argument("--temp", type=float, default=0.05)
    parser.add_argument("--cap", type=int, default=120, help="mỗi lĩnh vực tối đa bấy nhiêu văn bản train (fieldeval.balance)")
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--threads", type=int, default=6, help="số thread CPU cho torch")
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    data = fieldeval.load(args.data)
    labels = data["labels"]
    rows = fieldeval.balance(data["train"], args.cap)
    print(f"{len(labels)} lĩnh vực; train {len(rows)}/{len(data['train'])} văn bản, calib {len(data['calib'])}, "
          f"test {len(data['test'])}", flush=True)
    seconds = train(args, rows, labels)

    calib = fieldeval.predictions(data["calib"], fieldeval.cases(data["calib"], labels, seed=5),
                                  score(args.out, data["calib"], labels, args.device))
    threshold = fieldeval.pick_threshold(calib)
    test = fieldeval.predictions(data["test"], fieldeval.cases(data["test"], labels),
                                 score(args.out, data["test"], labels, args.device))
    report = {"task": "field", "base": args.base, "data": str(args.data), "template": TEMPLATE,
              "query_prefix": QUERY, "passage_prefix": PASSAGE, "labels": labels,
              "sizes": {"train_pool": len(data["train"]), "train_used": len(rows), "calib": len(data["calib"]),
                        "test": len(data["test"]), "dropped_duplicates": data["dropped"]},
              "args": {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(args).items()},
              "train_seconds": round(seconds),
              "min_cosine": threshold,
              "confidence": fieldeval.confidence_table(calib, threshold),
              "calib": fieldeval.at_threshold(calib, threshold),
              "test": {"top1": fieldeval.top1(test), "at_min_cosine": fieldeval.at_threshold(test, threshold)}}
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "labels"}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
