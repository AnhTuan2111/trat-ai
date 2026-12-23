"""Train bi-encoder cho trat-route (issue #64) từ intfloat/multilingual-e5-base.

Dữ liệu ở datasets/route/gov: 2.846 công văn công khai của Văn phòng Chính phủ, Thủ tướng (docs.jsonl), mỗi bản tôi đọc
rồi ghi bộ chủ trì trong 17 bộ, cơ quan (labels.tsv, quy ước ở convention.md; dòng "skip" là bản giao nhiều bộ ngang
nhau, giao UBND tỉnh... nên bỏ). Đầu vào là trích yếu, ứng viên là tên và chức năng của 17 bộ (units.json). Chia
train, dev, test theo sáu chữ đầu trích yếu (md5 % 5: 0 test, 1 dev), mỗi nhóm giữ tối đa 3 nhãn, để công văn cùng một
việc không nằm hai phía.

Nơi nhận ở cơ quan dùng hệ thống là phòng chứ không phải bộ, nên train kèm 442 văn bản tôi đọc rồi ghi phòng chủ trì trong
12 phòng của một ngân hàng (datasets/route/dept/cases.jsonl). Để model đọc chức năng nhiệm vụ chứ không thuộc lòng 12 phòng
ấy, mỗi bước chỉ đưa ra một phần các phòng, bỏ ngẫu nhiên vài ý trong chức năng của từng phòng, có lúc bỏ cả phần loại văn
bản và cơ quan gửi.

Mỗi bước lấy 16 trích yếu, mã hoá cùng 17 bộ, điểm là cosine chia nhiệt độ 0,05, loss là cross entropy trên 17 bộ. Sau
mỗi epoch chấm dev cấp bộ và dev cấp phòng (87 ca của datasets/route/cases.jsonl, không ca nào có trong phần train), lưu
epoch có tổng tỉ lệ đúng ở gợi ý đầu của hai dev cao nhất. Test cấp bộ chỉ chấm một lần ở cuối, ghi vào report.json; test
cấp phòng là bộ golden, chấm riêng qua scripts.golden_score.

    python -m scripts.train_route --out model/route/route-e5-base-v2 --epochs 5 --seed 1
"""
import argparse
import hashlib
import json
import random
import re
import time
from pathlib import Path

import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoTokenizer

from trat.route import candidate_text, doc_text
from trat.routemodel import DEFAULTS

GOV = Path("datasets/route/gov")
BANK = Path("datasets/route")
BASE = "intfloat/multilingual-e5-base"


def query(summary: str) -> str:
    s = re.sub(r"^\s*V/v\s*", "", summary, flags=re.I).strip().rstrip(".")
    return s[:1].upper() + s[1:]


def gov_split(q: str) -> str:
    h = int(hashlib.md5(" ".join(q.lower().split()[:6]).encode("utf-8")).hexdigest(), 16) % 5
    return "test" if h == 0 else "dev" if h == 1 else "train"


def gov_cases() -> dict[str, list[tuple[str, str]]]:
    docs = {}
    for line in (GOV / "docs.jsonl").open(encoding="utf-8"):
        d = json.loads(line)
        docs[d["docid"]] = query(d["summary"])
    out, seen = {"train": [], "dev": [], "test": []}, {}
    for line in (GOV / "labels.tsv").open(encoding="utf-8"):
        p = line.rstrip("\n").split("\t")
        if len(p) < 2 or p[1] == "skip":
            continue
        q = docs[p[0]]
        group = " ".join(q.lower().split()[:6])
        seen[group] = seen.get(group, 0) + 1
        if seen[group] <= 3:
            out[gov_split(q)].append((q, p[1]))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default=BASE)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--lr", type=float, default=2e-5)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--dept", type=int, default=12, help="số văn bản cấp phòng trong một bước, 0 là chỉ train cấp bộ")
    args = parser.parse_args()
    random.seed(args.seed)
    torch.manual_seed(args.seed)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    s = DEFAULTS
    tok = AutoTokenizer.from_pretrained(args.base)
    model = AutoModel.from_pretrained(args.base).to(dev)

    def enc(texts: list[str], max_length: int) -> torch.Tensor:
        b = tok(texts, padding=True, truncation=True, max_length=max_length, return_tensors="pt").to(dev)
        h = model(**b).last_hidden_state
        m = b["attention_mask"].unsqueeze(-1).to(h.dtype)
        return F.normalize(((h * m).sum(1) / m.sum(1)).float(), dim=-1)

    gov = gov_cases()
    gov_units = json.loads((GOV / "units.json").read_text(encoding="utf-8"))
    gov_ids = [u["id"] for u in gov_units]
    gov_texts = [s["passage_prefix"] + candidate_text({"name": u["name"], "duties": u["functions"]}) for u in gov_units]
    bank_units = json.loads((BANK / "units.json").read_text(encoding="utf-8"))
    bank_ids = [u["id"] for u in bank_units]
    bank_texts = [s["passage_prefix"] + candidate_text(u) for u in bank_units]
    bank = [(doc_text(c["doc"]), c["primary"]) for c in map(json.loads, (BANK / "cases.jsonl").open(encoding="utf-8"))]
    dept: dict[str, list[dict]] = {}
    for c in map(json.loads, (BANK / "dept" / "cases.jsonl").open(encoding="utf-8")):
        dept.setdefault(c["primary"], []).append(c["doc"])

    def dept_batch(size: int) -> tuple[list[str], list[str], list[int]]:
        """Văn bản, phần chữ của các phòng đem so, và chỗ của phòng chủ trì. Phòng ít nhãn được lấy thường xuyên hơn theo căn
        bậc hai, để pháp chế (83 văn bản) không lấn kiểm toán (8 văn bản)."""
        names = list(dept)
        picked = random.choices(names, weights=[len(dept[n]) ** 0.5 for n in names], k=size)
        shown = [u for u in bank_units if u["id"] in picked or random.random() < 0.7]
        texts = []
        for u in shown:
            parts = [x for x in u["duties"].rstrip(".").split("; ") if random.random() < 0.8] or [u["duties"]]
            random.shuffle(parts)
            texts.append(candidate_text({"name": u["name"], "duties": "; ".join(parts) + "."}))
        docs = []
        for n in picked:
            d = random.choice(dept[n])
            docs.append(doc_text(d) if random.random() < 0.7 else query(d["abstract"]))
        ids = [u["id"] for u in shown]
        return docs, texts, [ids.index(n) for n in picked]

    def accuracy(rows: list[tuple[str, str]], texts: list[str], ids: list[str]) -> tuple[int, int]:
        model.eval()
        with torch.no_grad():
            units = enc(texts, s["passage_max_length"])
            qs = torch.cat([enc([s["query_prefix"] + q for q, _ in rows[i:i + 64]], s["query_max_length"])
                            for i in range(0, len(rows), 64)])
            order = (qs @ units.T).argsort(1, descending=True).tolist()
        model.train()
        gold = [ids.index(label) for _, label in rows]
        return sum(o[0] == g for o, g in zip(order, gold)), sum(g in o[:3] for o, g in zip(order, gold))

    train = list(gov["train"])
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr)
    log, best = [], None
    for epoch in range(1, args.epochs + 1):
        random.shuffle(train)
        total, started = 0.0, time.time()
        for i in range(0, len(train), 16):
            batch = train[i:i + 16]
            with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
                units = enc(gov_texts, s["passage_max_length"])
                qs = enc([s["query_prefix"] + q for q, _ in batch], s["query_max_length"])
            loss = F.cross_entropy(qs @ units.T / s["temperature"],
                                   torch.tensor([gov_ids.index(label) for _, label in batch], device=dev))
            if args.dept:
                docs, texts, gold = dept_batch(args.dept)
                loss.backward()
                with torch.autocast(dev, dtype=torch.bfloat16, enabled=dev == "cuda"):
                    units = enc([s["passage_prefix"] + t for t in texts], s["passage_max_length"])
                    qs = enc([s["query_prefix"] + d for d in docs], s["query_max_length"])
                loss = F.cross_entropy(qs @ units.T / s["temperature"], torch.tensor(gold, device=dev))
            loss.backward()
            opt.step()
            opt.zero_grad()
            total += loss.item() * len(batch)
        row = {"epoch": epoch, "loss": round(total / len(train), 4), "dev": accuracy(gov["dev"], gov_texts, gov_ids),
               "bank_dev": accuracy(bank, bank_texts, bank_ids), "seconds": int(time.time() - started)}
        log.append(row)
        print(json.dumps(row), flush=True)
        score = row["dev"][0] / len(gov["dev"]) + row["bank_dev"][0] / len(bank)
        if best is None or score > best[0]:
            best = (score, epoch)
            model.save_pretrained(args.out, state_dict={k: v.half() for k, v in model.state_dict().items()})
            tok.save_pretrained(args.out)
    model = AutoModel.from_pretrained(args.out).to(dev).float()
    report = {**DEFAULTS, "base": args.base, "seed": args.seed, "lr": args.lr, "best_epoch": best[1], "epochs": log,
              "cases": {k: len(v) for k, v in gov.items()},
              "dept_per_step": args.dept, "dept_cases": sum(map(len, dept.values())),
              "test": accuracy(gov["test"], gov_texts, gov_ids), "bank_dev": accuracy(bank, bank_texts, bank_ids)}
    print(json.dumps({k: report[k] for k in ("best_epoch", "test", "bank_dev", "cases")}))
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
