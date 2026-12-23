"""Train model gắn nhãn trường cho tờ khai hoạt động báo chí (trat/formmodel.py) từ intfloat/multilingual-e5-small.

Dữ liệu sinh ngay trong lúc train bằng scripts/form_synth.py, mỗi bước một mẻ tờ khai mới, cắt ngẫu nhiên một cửa sổ 512 token.
Lối ra có 61 nhãn BIO và một điểm "bắt đầu một người"; loss là cross entropy cộng BCE. Cuối cùng chấm trên 300 tờ sinh từ hạt
giống khác: tỉ lệ đoạn chữ đúng cả vị trí lẫn nhãn.

    python -m scripts.train_form --out model/form/form-e5s-v1 --steps 9000
"""
import argparse
import json
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import AutoModelForTokenClassification, AutoTokenizer

from scripts.form_synth import LABELS, make
from trat.formmodel import WINDOW

ID = {label: i for i, label in enumerate(LABELS)}


def encode(tok, form: dict) -> tuple[list[int], list[int], list[int]]:
    """Token, nhãn từng token, và token nào mở đầu thông tin một người."""
    enc = tok(form["text"].replace("\n", "¶"), return_offsets_mapping=True, add_special_tokens=False, verbose=False)
    owner = {}
    for a, b, label, new in form["spans"]:
        for i in range(a, b):
            owner[i] = (a, label, new)
    marks, tags, seen = sorted(form["starts"]), [], set()
    begins = [0] * len(enc["input_ids"])
    k = 0
    for t, (a, b) in enumerate(enc["offset_mapping"]):
        while k < len(marks) and b > marks[k] and (b > a):
            begins[t] = 1
            k += 1
        hit = next((owner[i] for i in range(a, b) if i in owner), None)
        if not hit:
            tags.append(0)
            continue
        first = hit[0] not in seen
        seen.add(hit[0])
        tags.append(ID[("B-" if first and hit[2] else "I-") + hit[1]])
    return enc["input_ids"], tags, begins


class Forms(torch.utils.data.IterableDataset):
    def __init__(self, base: str, seed: int):
        self.base, self.seed = base, seed

    def __iter__(self):
        info = torch.utils.data.get_worker_info()
        random.seed(self.seed * 1000 + (info.id if info else 0))
        tok = AutoTokenizer.from_pretrained(self.base)
        while True:
            ids, tags, begins = encode(tok, make())
            body = WINDOW - 2
            a = random.randint(0, len(ids) - body) if len(ids) > body and random.random() < 0.8 else 0
            yield [tok.cls_token_id] + ids[a:a + body] + [tok.sep_token_id], [-100] + tags[a:a + body] + [-100], [-1] + begins[a:a + body] + [-1]


def collate(rows, pad=1):
    n = max(len(r[0]) for r in rows)
    fill = lambda k, v: torch.tensor([r[k] + [v] * (n - len(r[k])) for r in rows])
    return fill(0, pad), torch.tensor([[1] * len(r[0]) + [0] * (n - len(r[0])) for r in rows]), fill(1, -100), fill(2, -1)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="intfloat/multilingual-e5-small")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--steps", type=int, default=9000)
    parser.add_argument("--batch", type=int, default=20)
    parser.add_argument("--lr", type=float, default=6e-5)
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    torch.manual_seed(args.seed)
    tok = AutoTokenizer.from_pretrained(args.base)
    model = AutoModelForTokenClassification.from_pretrained(args.base, num_labels=len(LABELS) + 1).cuda()
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    plan = torch.optim.lr_scheduler.OneCycleLR(opt, args.lr, total_steps=args.steps + 1, pct_start=0.06)
    loader = iter(torch.utils.data.DataLoader(Forms(args.base, args.seed), batch_size=args.batch, collate_fn=collate, num_workers=6, prefetch_factor=6))
    started, total = time.time(), 0.0
    for step in range(1, args.steps + 1):
        ids, mask, tags, begins = (x.cuda(non_blocking=True) for x in next(loader))
        with torch.autocast("cuda", dtype=torch.bfloat16):
            logits = model(input_ids=ids, attention_mask=mask).logits
        logits = logits.float()
        on = begins >= 0
        loss = F.cross_entropy(logits[..., :-1].flatten(0, 1), tags.flatten()) + \
            F.binary_cross_entropy_with_logits(logits[..., -1][on], begins[on].float(), pos_weight=torch.tensor(5.0).cuda())
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        plan.step()
        opt.zero_grad()
        total += loss.item()
        if step % 250 == 0:
            print(json.dumps({"step": step, "loss": round(total / 250, 4), "seconds": int(time.time() - started)}), flush=True)
            total = 0.0
        if step % 1500 == 0 or step == args.steps:
            args.out.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(args.out, state_dict={k: v.half() for k, v in model.state_dict().items()})
            tok.save_pretrained(args.out)
            (args.out / "labels.json").write_text(json.dumps(LABELS), encoding="utf-8")
    from trat.formmodel import FormModel
    reader, right, wanted, given = FormModel("cuda"), 0, 0, 0
    random.seed(987654)
    for _ in range(300):
        form = make()
        gold = {(form["text"][a:b].strip(" .,;|\n"), k) for a, b, k, _ in form["spans"]}
        got = {(s["text"].strip(" .,;|\n"), s["label"]) for s in reader.tag(args.out, form["text"])}
        right, wanted, given = right + len(gold & got), wanted + len(gold), given + len(got)
    report = {"base": args.base, "steps": args.steps, "batch": args.batch, "lr": args.lr, "seed": args.seed,
              "synthetic_precision": round(right / given, 4), "synthetic_recall": round(right / wanted, 4)}
    print(json.dumps(report), flush=True)
    (args.out / "report.json").write_text(json.dumps(report, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
