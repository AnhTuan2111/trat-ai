"""Fine-tune cross-encoder cho trat-related (issue #62) trên các cặp gắn nhãn tay ở datasets/related.

Các bước:
1. Nạp BAAI/bge-reranker-v2-m3 (568 triệu tham số). Card 6 GB không đủ cho AdamW trên cả model, nên đóng băng embedding
   và các lớp dưới, chỉ train --free lớp trên cùng với đầu phân loại.
2. Train trên cặp của tập train (nhãn U bỏ ra, nhãn khác 0 là liên quan), loss BCE có pos_weight vì cặp liên quan ít.
   Sau mỗi epoch chấm AP trên tập val, giữ epoch tốt nhất.
3. Chọn ngưỡng min_score cho F1 cao nhất trên val (tối đa 5 ứng viên mỗi ca).
4. Cắt bảng embedding 250 nghìn token còn token chữ Latin cộng token gặp trong datasets/docs, datasets/gov và các tệp
   --corpus (mỗi dòng một đoạn chữ, hay dạng "ảnh<TAB>chữ"); ghi remap.npy để đổi id của tokenizer gốc sang id mới.
5. Lưu weights fp16, tokenizer, remap.npy, report.json (min_score, số đo val, số token giữ lại).

    python -m scripts.train_related --base BAAI/bge-reranker-v2-m3 --out model/related/related-bge-m3-v1
"""
import argparse
import json
import random
import unicodedata
from pathlib import Path

from scripts.bench_related import DATA, POSITIVE, best_threshold, candidate_texts, evaluate, load, query_text

PUNCT = set(".,;:!?()[]{}/-_'\"%&+*=<>@#$°")


def latin(piece: str) -> bool:
    """Token chỉ gồm chữ Latin (cả chữ Việt có dấu), chữ số, dấu câu thường gặp."""
    for ch in piece.replace("▁", ""):
        base = unicodedata.normalize("NFD", ch.lower())[0]
        if not ((base.isascii() and (base.isalnum() or base in PUNCT)) or base == "đ"):
            return False
    return True


def corpus_texts(extra: list[Path]) -> list[str]:
    texts = []
    meta = Path("datasets/docs/meta.jsonl")
    if meta.exists():
        for line in meta.open(encoding="utf-8"):
            row = json.loads(line)
            texts += [row.get("summary") or "", row.get("issuer") or ""]
    for path in Path("datasets/docs/text").glob("*.json"):
        row = json.loads(path.read_text(encoding="utf-8"))
        texts += [row.get("first") or "", row.get("last") or ""]
    for path in list(Path("datasets/gov").glob("*.txt")) + extra:
        texts += [line.split("\t", 1)[-1] for line in path.open(encoding="utf-8")]
    return texts


def keep_ids(tokenizer, extra: list[Path]) -> list[int]:
    keep = {i for piece, i in tokenizer.get_vocab().items() if latin(piece)} | set(tokenizer.all_special_ids)
    texts = list(dict.fromkeys(t for t in corpus_texts(extra) if t.strip()))
    for start in range(0, len(texts), 1024):
        for row in tokenizer(texts[start:start + 1024])["input_ids"]:
            keep.update(row)
    return sorted(keep)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="BAAI/bge-reranker-v2-m3")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--free", type=int, default=6, help="số lớp trên cùng được train")
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--max-length", type=int, default=192)
    parser.add_argument("--corpus", type=Path, nargs="*", default=[], help="thêm chữ để giữ token khi cắt từ vựng")
    args = parser.parse_args()

    import numpy as np
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer
    torch.manual_seed(0)
    random.seed(0)
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tok = AutoTokenizer.from_pretrained(args.base)
    model = AutoModelForSequenceClassification.from_pretrained(args.base).to(device)
    for p in model.parameters():
        p.requires_grad = False
    layers = model.roberta.encoder.layer
    for p in [*(p for layer in layers[len(layers) - args.free:] for p in layer.parameters()),
              *model.classifier.parameters()]:
        p.requires_grad = True

    cases, labels = load(args.data, "train")
    pairs = [(query_text(c), text, float(labels[(c["qid"], x["id"])] in POSITIVE))
             for c in cases for x, text in zip(c["candidates"], candidate_texts(c))
             if labels[(c["qid"], x["id"])] != "U"]
    positives = sum(p[2] for p in pairs)
    val_cases, val_labels = load(args.data, "val")
    print(f"train {len(cases)} ca, {len(pairs)} cặp, {positives:.0f} liên quan; val {len(val_cases)} ca", flush=True)

    def score_cases(rows: list[dict]) -> list[list[float]]:
        model.eval()
        out = []
        for case in rows:
            texts = candidate_texts(case)
            enc = tok([query_text(case)] * len(texts), texts, padding=True, truncation=True,
                      max_length=args.max_length, return_tensors="pt").to(device)
            with torch.no_grad(), torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                out.append(torch.sigmoid(model(**enc).logits[:, 0].float()).tolist())
        return out

    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=args.lr, weight_decay=0.01)
    steps = args.epochs * ((len(pairs) + args.batch - 1) // args.batch)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / (0.1 * steps)) * max(0.0, 1 - s / steps))
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=torch.tensor((len(pairs) - positives) / positives / 2).to(device))
    best, best_state, history = -1.0, None, []
    for epoch in range(1, args.epochs + 1):
        model.train()
        random.shuffle(pairs)
        total = 0.0
        for start in range(0, len(pairs), args.batch):
            chunk = pairs[start:start + args.batch]
            enc = tok([p[0] for p in chunk], [p[1] for p in chunk], padding=True, truncation=True,
                      max_length=args.max_length, return_tensors="pt").to(device)
            with torch.autocast(device, dtype=torch.bfloat16, enabled=device == "cuda"):
                logits = model(**enc).logits[:, 0].float()
            loss = loss_fn(logits, torch.tensor([p[2] for p in chunk], device=device))
            loss.backward()
            opt.step()
            sched.step()
            opt.zero_grad()
            total += loss.item() * len(chunk)
        val = evaluate(val_cases, val_labels, score_cases(val_cases))
        history.append({"epoch": epoch, "loss": round(total / len(pairs), 4), "val_ap": val["ap"]})
        print(json.dumps(history[-1]), flush=True)
        if val["ap"] > best:
            best = val["ap"]
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    val_scores = score_cases(val_cases)
    threshold = best_threshold(val_cases, val_labels, val_scores)
    val = evaluate(val_cases, val_labels, val_scores, threshold)

    keep = keep_ids(tok, args.corpus)
    emb = model.roberta.embeddings.word_embeddings.weight.data.cpu()
    unk = keep.index(tok.unk_token_id)
    remap = np.full(emb.shape[0], unk, dtype=np.int32)
    remap[keep] = np.arange(len(keep), dtype=np.int32)
    model = model.cpu()
    new = torch.nn.Embedding(len(keep), emb.shape[1], padding_idx=int(remap[tok.pad_token_id]))
    new.weight.data = emb[keep].clone()
    model.roberta.embeddings.word_embeddings = new
    model.config.vocab_size = len(keep)
    model.config.pad_token_id = int(remap[tok.pad_token_id])
    args.out.mkdir(parents=True, exist_ok=True)
    model.half().save_pretrained(args.out)
    tok.save_pretrained(args.out)
    np.save(args.out / "remap.npy", remap)
    report = {"base": args.base, "free_layers": args.free, "lr": args.lr, "epochs": history,
              "train_cases": len(cases), "train_pairs": len(pairs), "min_score": threshold, "val": val,
              "kept_tokens": len(keep), "max_length": args.max_length}
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"min_score": threshold, "val": val, "kept_tokens": len(keep)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
