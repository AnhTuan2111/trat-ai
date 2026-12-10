"""Fine-tune multilingual-e5-small cho bước tìm đoạn của chatbot hỏi đáp, chạy tiếp được khi phiên bị cắt (issue #36, #33).

    python -m scripts.train_rag_embed --passages passages.jsonl --questions q_gemma4-31b.jsonl --out model/embed/rag-e5-small-v1 \
        --ckpt out/rag/ckpt --hub-repo <user>/trat-rag-e5-ckpt --max-minutes 500

Dữ liệu là cặp câu hỏi và đoạn văn do scripts/rag_pairs.py sinh từ văn bản ngoài tập test và val. Trước khi train, script
lọc cặp theo cách của Promptagator và InPars: e5 gốc phải xếp đoạn nguồn trong --keep-top đoạn đầu cho câu hỏi đó, không thì
câu hỏi có thể sai hay quá chung chung. Mỗi câu hỏi còn lấy một đoạn khó (hard negative), tức đoạn của văn bản khác mà e5 gốc
xếp hạng --neg-from tới --neg-to. Loss là cross entropy trên cosine chia --temp giữa câu hỏi với mọi đoạn đúng và đoạn khó
trong batch (InfoNCE), như cách train e5.

5% văn bản giữ lại làm val, chấm recall@1 và recall@5 trên toàn bộ đoạn sau mỗi epoch. Golden set chấm sau bằng
scripts/bench_rag.py --embed <out>.

Checkpoint (trat/checkpoint.py) được lưu sau mỗi --save-every bước và khi chạy quá --max-minutes. Có --hub-repo thì
checkpoint được đẩy lên repo private trên Hugging Face, và lần chạy sau, ở máy nào cũng vậy, tải về rồi chạy tiếp. Script
thoát với mã 3 khi dừng vì hết giờ, để người chạy biết còn phải chạy tiếp.
"""
import argparse
import json
import random
import sys
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

from trat import checkpoint as ck

BASE = "intfloat/multilingual-e5-small"


def encode(model, tokenizer, texts: list[str], max_length: int, device: str):
    enc = tokenizer(texts, padding=True, truncation=True, max_length=max_length, return_tensors="pt").to(device)
    hidden = model(**enc).last_hidden_state
    mask = enc["attention_mask"].unsqueeze(-1).float()
    return F.normalize((hidden * mask).sum(1) / mask.sum(1), dim=-1)


@torch.inference_mode()
def embed_all(model, tokenizer, texts: list[str], prefix: str, max_length: int, device: str) -> torch.Tensor:
    out = []
    for i in range(0, len(texts), 64):
        with torch.autocast(device, enabled=device == "cuda"):
            out.append(encode(model, tokenizer, [prefix + t for t in texts[i:i + 64]], max_length, device).float())
    return torch.cat(out)


def prepare(args, model, tokenizer) -> dict:
    """Ghép câu hỏi với đoạn, chia val theo văn bản, lọc cặp và lấy đoạn khó bằng e5 gốc."""
    passages = [json.loads(l) for l in args.passages.read_text(encoding="utf-8").splitlines() if l.strip()]
    pid_index = {p["pid"]: i for i, p in enumerate(passages)}
    pairs = []
    for line in args.questions.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        if q["question"] and q["pid"] in pid_index:
            pairs.append({"q": q["question"], "p": pid_index[q["pid"]]})
    docs = sorted({passages[x["p"]]["docid"] for x in pairs})
    random.Random(args.seed).shuffle(docs)
    val_docs = set(docs[:max(1, len(docs) // 20)])
    texts = [p["text"] for p in passages]
    pv = embed_all(model, tokenizer, texts, "passage: ", args.p_len, args.device)
    qv = embed_all(model, tokenizer, [x["q"] for x in pairs], "query: ", args.q_len, args.device)
    order = (qv @ pv.T).argsort(dim=1, descending=True).cpu()
    train, val, dropped = [], [], 0
    for x, ranks in zip(pairs, order.tolist()):
        if passages[x["p"]]["docid"] in val_docs:
            val.append(x)
            continue
        if x["p"] not in ranks[:args.keep_top]:
            dropped += 1
            continue
        doc = passages[x["p"]]["docid"]
        negs = [r for r in ranks[args.neg_from:args.neg_to] if passages[r]["docid"] != doc]
        train.append({**x, "n": negs[0] if negs else ranks[-1]})
    print(f"{len(pairs)} cặp: train {len(train)}, val {len(val)}, bỏ {dropped} vì e5 gốc không xếp đoạn nguồn trong "
          f"{args.keep_top} đoạn đầu", flush=True)
    return {"texts": texts, "train": train, "val": val}


@torch.inference_mode()
def recall(model, tokenizer, data: dict, args) -> dict:
    if not data["val"]:
        return {"r1": 0.0, "r5": 0.0}
    model.eval()
    pv = embed_all(model, tokenizer, data["texts"], "passage: ", args.p_len, args.device)
    qv = embed_all(model, tokenizer, [x["q"] for x in data["val"]], "query: ", args.q_len, args.device)
    top = (qv @ pv.T).topk(5, dim=1).indices.cpu().tolist()
    model.train()
    n = max(1, len(top))
    return {"r1": sum(x["p"] == t[0] for x, t in zip(data["val"], top)) / n,
            "r5": sum(x["p"] in t for x, t in zip(data["val"], top)) / n}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--passages", type=Path, required=True)
    p.add_argument("--questions", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--base", default=BASE)
    p.add_argument("--ckpt", type=Path, default=Path("out/rag/ckpt"))
    p.add_argument("--hub-repo", default="", help="repo private trên Hugging Face để cất checkpoint")
    p.add_argument("--epochs", type=int, default=2)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--lr", type=float, default=2e-5)
    p.add_argument("--temp", type=float, default=0.02)
    p.add_argument("--q-len", type=int, default=64)
    p.add_argument("--p-len", type=int, default=320)
    p.add_argument("--keep-top", type=int, default=20)
    p.add_argument("--neg-from", type=int, default=5)
    p.add_argument("--neg-to", type=int, default=30)
    p.add_argument("--save-every", type=int, default=300)
    p.add_argument("--max-minutes", type=float, default=0, help="quá số phút này thì lưu checkpoint rồi thoát, 0 là không giới hạn")
    p.add_argument("--seed", type=int, default=36)
    p.add_argument("--device", default="cuda" if torch.cuda.is_available() else "cpu")
    args = p.parse_args()
    started = time.time()
    torch.manual_seed(args.seed)

    if args.hub_repo and not (args.ckpt / "last" / "state.pt").exists():
        print("tải checkpoint từ Hugging Face:", ck.pull(args.ckpt, args.hub_repo), flush=True)
    state = ck.load(args.ckpt)
    source = str(state["folder"]) if state else args.base
    tokenizer = AutoTokenizer.from_pretrained(source)
    model = AutoModel.from_pretrained(source).to(args.device).train()
    # Ma trận embedding 250 nghìn token chiếm 96 triệu trong 118 triệu tham số; để nguyên như scripts/train_field.py.
    model.embeddings.word_embeddings.weight.requires_grad_(False)
    params = [x for x in model.parameters() if x.requires_grad]
    if state:
        data = json.loads((state["folder"] / "data.json").read_text(encoding="utf-8"))
    else:
        data = prepare(args, model, tokenizer)
    per_epoch = (len(data["train"]) + args.batch - 1) // args.batch
    steps = args.epochs * per_epoch
    warmup = max(1, int(0.1 * steps))
    optimizer = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    scheduler = torch.optim.lr_scheduler.LambdaLR(
        optimizer, lambda s: min(1.0, (s + 1) / warmup) * max(0.0, (steps - s) / steps))
    scaler = torch.amp.GradScaler(enabled=args.device == "cuda")
    step, history = 0, []
    if state:
        optimizer.load_state_dict(state["optimizer"])
        scheduler.load_state_dict(state["scheduler"])
        scaler.load_state_dict(state["scaler"])
        step, history = state["step"], state["history"]
        print(f"chạy tiếp từ bước {step}/{steps}, checkpoint lưu ở {state['platform']} ({state['gpu']})", flush=True)
    else:
        history.append({"step": 0, **recall(model, tokenizer, data, args)})
        print("val e5 gốc:", history[-1], flush=True)

    def save() -> None:
        def weights(folder: Path) -> None:
            model.save_pretrained(folder)
            tokenizer.save_pretrained(folder)
            (folder / "data.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        ck.save(args.ckpt, {"step": step, "history": history, "optimizer": optimizer.state_dict(),
                            "scheduler": scheduler.state_dict(), "scaler": scaler.state_dict(), "args": vars(args)},
                weights)
        if args.hub_repo:
            ck.push(args.ckpt, args.hub_repo)
        print(f"lưu checkpoint bước {step}", flush=True)

    total = 0.0
    while step < steps:
        epoch, idx = divmod(step, per_epoch)
        # Thứ tự batch của mỗi epoch chỉ phụ thuộc seed và epoch, nên chạy tiếp từ bước nào cũng ra cùng thứ tự.
        order = list(range(len(data["train"])))
        random.Random(args.seed * 1000 + epoch).shuffle(order)
        batch = [data["train"][i] for i in order[idx * args.batch:(idx + 1) * args.batch]]
        with torch.autocast(args.device, enabled=args.device == "cuda"):
            q = encode(model, tokenizer, ["query: " + x["q"] for x in batch], args.q_len, args.device)
            docs = encode(model, tokenizer, ["passage: " + data["texts"][i]
                                             for i in [x["p"] for x in batch] + [x["n"] for x in batch]],
                          args.p_len, args.device)
        logits = (q.float() @ docs.float().T) / args.temp
        # Hai câu hỏi cùng một đoạn nguồn thì đoạn của câu kia không tính là đoạn sai.
        same = torch.tensor([[x["p"] == y["p"] and i != j for j, y in enumerate(batch)] + [False] * len(batch)
                             for i, x in enumerate(batch)], device=args.device)
        loss = F.cross_entropy(logits.masked_fill(same, -1e4), torch.arange(len(batch), device=args.device))
        optimizer.zero_grad()
        scaler.scale(loss).backward()
        scaler.unscale_(optimizer)
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        scaler.step(optimizer)
        scaler.update()
        scheduler.step()
        step += 1
        total += loss.item()
        if step % 20 == 0:
            print(f"bước {step}/{steps} loss {total / 20:.3f} {time.time() - started:.0f}s", flush=True)
            total = 0.0
        if step % per_epoch == 0:
            history.append({"step": step, **recall(model, tokenizer, data, args)})
            print("val:", history[-1], flush=True)
        if step % args.save_every == 0 or step == steps:
            save()
        if args.max_minutes and time.time() - started > args.max_minutes * 60 and step < steps:
            save()
            print("hết giờ, chạy lại cùng lệnh để train tiếp", flush=True)
            sys.exit(3)

    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    (args.out / "report.json").write_text(json.dumps(
        {"base": args.base, "train_pairs": len(data["train"]), "val_pairs": len(data["val"]), "history": history,
         "platform": ck.where(), "gpu": ck.gpu_name(), "args": {k: str(v) for k, v in vars(args).items()}},
        ensure_ascii=False, indent=1), encoding="utf-8")
    print("xong:", args.out, history[-1], flush=True)


if __name__ == "__main__":
    main()
