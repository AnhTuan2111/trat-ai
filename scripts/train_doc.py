"""Fine-tune BamiBERT cho phân loại loại văn bản và trích thông tin (issue #6), rồi chấm trên tập test.

    python -m scripts.train_doc datasets/docs --task type   --out model/doc/type
    python -m scripts.train_doc datasets/docs --task fields --out model/doc/fields
    python -m scripts.train_doc datasets/docs --task abstract --out model/doc/type-abstract

Dữ liệu là datasets/docs: meta.jsonl (đáp án lấy từ vanban.chinhphu.vn bằng scripts.gov_docs) và text/ (chữ trang đầu,
trang cuối do scripts.doc_text lấy ra, từ lớp text hay từ OCR). Chia train, val, test theo văn bản, ghi ở
datasets/docs/split.json; bản OCR của một văn bản luôn nằm cùng phần với bản lớp text của nó.

--task type: phân loại câu, nhãn là loại văn bản; loại có dưới MIN_DOCS văn bản gộp thành "Khác".
--task abstract: như type nhưng đầu vào chỉ là trích yếu trong meta.jsonl (issue #11), cho lúc soạn văn bản đi khi hệ
thống chỉ gửi trích yếu. Không cần text/, không ghi split.json: văn bản đã chia thì theo split.json, văn bản chưa chia thì
theo mã băm docid như split(). Ghi thêm "min_confidence" vào report.json: ngưỡng nhỏ nhất mà trên tập val các dự đoán
từ ngưỡng đó trở lên đúng ít nhất TARGET_PRECISION; dưới ngưỡng thì máy chủ trả null.
--task fields: gắn nhãn token BIO cho số ký hiệu, ngày ban hành, trích yếu, người ký. Đáp án được dò lại vào chữ văn bản
trên chuỗi đã bỏ dấu, viết thường (độ dài giữ nguyên nên vị trí khớp dùng thẳng cho chữ gốc); văn bản không dò ra số
ký hiệu và ngày thì không dùng để train.

Chấm: tỷ lệ đúng trên tập test, tách theo nguồn chữ (lớp text, OCR), kèm mốc so sánh bằng luật đơn giản. Kết quả ghi ở
<out>/report.json.
"""
import argparse
import json
import random
import re
import time
import zlib
from collections import Counter
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer

from trat import docmodel
from trat.docmodel import FIELDS, LABELS, fold, to_date
from trat.heading import strip_stamp

BASE = "model/bamibert"
MIN_DOCS = 8
TARGET_PRECISION = 0.9


def words_pattern(value: str) -> str:
    words = re.findall(r"\w+", fold(value))
    return r"\W{0,3}".join(re.escape(w) for w in words) if words else ""


def find(value: str, text: str, folded: str, start: int = 0) -> tuple[int, int] | None:
    if not value:
        return None
    pattern = words_pattern(value)
    match = re.search(pattern, folded[start:]) if pattern else None
    return (match.start() + start, match.end() + start) if match else None


def find_date(date: str, folded: str) -> tuple[int, int] | None:
    # meta.jsonl của cổng ghi ngày dd-mm-yyyy, nhãn gắn tay ghi dd/mm/yyyy: nhận cả hai
    day, month, year = (int(x) for x in re.split(r"[-/]", date))
    match = re.search(rf"ngay\s*0?{day}\s*thang\s*0?{month}\s*nam\s*{year}", folded)
    return match.span() if match else None


def load(folder: Path, text_dir: Path | None = None, strip: bool = False):
    meta = {}
    for line in (folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:  # dòng cuối đang được scripts.gov_docs ghi dở
            continue
        meta[row["docid"]] = row
    docs = []
    for path in sorted((text_dir or folder / "text").glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc["docid"] in meta and doc["first"].strip():
            if strip:  # máy chủ bỏ chữ dấu "ĐẾN" khỏi phần đầu trước khi gọi model (issue #66), train cũng vậy
                doc["first"] = strip_stamp(doc["first"])
            docs.append({**doc, "meta": meta[doc["docid"]]})
    return docs


def split(folder: Path, docs: list[dict]) -> dict:
    """Văn bản đã chia thì giữ nguyên phần cũ, để tập test không đổi giữa các lần train; văn bản mới thêm vào chia theo
    mã băm của docid (15% test, 10% val), chạy lại vẫn ra cùng kết quả."""
    path = folder / "split.json"
    if not docs:
        raise SystemExit(f"không có chữ văn bản nào trong {folder / 'text'}, chạy scripts.doc_text trước")
    parts = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"test": [], "val": [], "train": []}
    known = {docid for ids in parts.values() for docid in ids}
    for docid in sorted({d["docid"] for d in docs} - known):
        bucket = zlib.crc32(docid.encode()) % 100
        parts["test" if bucket < 15 else "val" if bucket < 25 else "train"].append(docid)
    parts = {name: sorted(ids) for name, ids in parts.items()}
    path.write_text(json.dumps(parts, ensure_ascii=False, indent=1), encoding="utf-8")
    return parts


def spans(doc: dict, text: str) -> dict:
    folded = fold(text)
    m = doc["meta"]
    found = {"number": find(m.get("number", ""), text, folded), "date": find_date(m["date"], folded) if m.get("date") else None,
             "summary": find(m.get("summary", ""), text, folded)}
    # người ký ở cuối văn bản: tìm từ trang cuối trước
    cut = len(doc["first"])
    found["signer"] = find(m.get("signer", ""), text, folded, cut if doc["last"] else 0) or find(m.get("signer", ""), text, folded)
    return found


def batches(items, size, shuffle):
    order = list(range(len(items)))
    if shuffle:
        random.shuffle(order)
    for i in range(0, len(order), size):
        chunk = [items[j] for j in order[i:i + size]]
        width = max(len(c["ids"]) for c in chunk)
        ids = torch.full((len(chunk), width), 1)
        mask = torch.zeros((len(chunk), width), dtype=torch.long)
        labels = torch.full((len(chunk), width), -100) if "tags" in chunk[0] else torch.tensor([c["label"] for c in chunk])
        for row, c in enumerate(chunk):
            ids[row, :len(c["ids"])] = torch.tensor(c["ids"])
            mask[row, :len(c["ids"])] = 1
            if "tags" in c:
                labels[row, :len(c["tags"])] = torch.tensor(c["tags"])
        yield ids, mask, labels, chunk


def train(model, train_items, val_items, epochs, lr, batch_size, device, score_fn):
    model.to(device)
    optimizer = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01)
    steps = epochs * ((len(train_items) + batch_size - 1) // batch_size)
    scheduler = torch.optim.lr_scheduler.OneCycleLR(optimizer, max_lr=lr, total_steps=steps, pct_start=0.1)
    scaler = torch.amp.GradScaler(enabled=device.startswith("cuda"))
    best, best_state = -1.0, None
    for epoch in range(epochs):
        model.train()
        total = 0.0
        for ids, mask, labels, _ in batches(train_items, batch_size, True):
            with torch.autocast("cuda", dtype=torch.float16, enabled=device.startswith("cuda")):
                loss = model(input_ids=ids.to(device), attention_mask=mask.to(device), labels=labels.to(device)).loss
            optimizer.zero_grad()
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            total += loss.item()
        score = score_fn(model, val_items)
        print(f"epoch {epoch + 1}/{epochs} train loss {total:.2f} val {score:.4f}", flush=True)
        if score > best:
            best, best_state = score, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    model.load_state_dict(best_state)
    return best


def predict_logits(model, items, device):
    model.eval()
    out = []
    with torch.no_grad():
        for ids, mask, _, chunk in batches(items, 4, False):
            logits = model(input_ids=ids.to(device), attention_mask=mask.to(device)).logits.float().cpu()
            out += [(c, logits[i, :len(c["ids"])] if logits.dim() == 3 else logits[i]) for i, c in enumerate(chunk)]
    return out


def same(a: str, b: str) -> bool:
    return re.sub(r"\W+", "", fold(a)) == re.sub(r"\W+", "", fold(b))


def extract(item, logits) -> dict:
    return {f: value for f, (value, _) in docmodel.extract(logits.softmax(-1), item["offsets"], item["text"]).items()}


def rule_fields(text: str) -> dict:
    """Mốc so sánh: số ký hiệu là cụm sau chữ "Số:", ngày là cụm "ngày ... tháng ... năm ..." đầu tiên."""
    folded = fold(text)
    out = {}
    m = re.search(r"so\s*:\s*(\S+)", folded)
    if m:
        out["number"] = text[m.start(1):m.end(1)]
    d = re.search(r"ngay\s*\d{1,2}\s*thang\s*\d{1,2}\s*nam\s*\d{4}", folded)
    if d:
        out["date"] = text[d.start():d.end()]
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--task", choices=["type", "fields", "abstract"], required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--epochs", type=int, default=6)
    parser.add_argument("--lr", type=float, default=3e-5)
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--base", default=BASE, help="model khởi đầu; mặc định BamiBERT gốc, đưa model cũ vào để train tiếp")
    parser.add_argument("--strip-stamp", action="store_true", help="bỏ chữ dấu ĐẾN khỏi phần đầu như máy chủ")
    parser.add_argument("--text", type=Path, help="thư mục chữ do scripts.doc_text ghi, mặc định <thư mục>/text")
    args = parser.parse_args()
    random.seed(0)
    torch.manual_seed(0)
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(BASE)
    if args.task == "abstract":
        model, report = train_abstract(args, tokenizer, device)
        save(args, model, tokenizer, report)
        return
    docs = load(args.folder, args.text, args.strip_stamp)
    parts = split(args.folder, docs)
    part_of = {docid: name for name, ids in parts.items() for docid in ids}
    items = {"train": [], "val": [], "test": []}
    report = {"task": args.task, "docs": len({d["docid"] for d in docs}), "texts": len(docs)}

    if args.task == "type":
        counts = Counter(d["meta"]["type"] for d in docs if part_of[d["docid"]] == "train")
        classes = sorted(t for t, n in counts.items() if n >= MIN_DOCS) + ["Khác"]
        for doc in docs:
            text, ids, offsets = docmodel.encode(tokenizer, doc["first"], doc["last"])
            label = classes.index(doc["meta"]["type"]) if doc["meta"]["type"] in classes else len(classes) - 1
            items[part_of[doc["docid"]]].append({"ids": ids, "label": label, "doc": doc})
        model = AutoModelForSequenceClassification.from_pretrained(BASE, num_labels=len(classes))

        def accuracy(model, val):
            preds = predict_logits(model, val, device)
            return sum(int(l.argmax()) == c["label"] for c, l in preds) / max(len(preds), 1)

        start = time.time()
        report["val_best"] = train(model, items["train"], items["val"], args.epochs, args.lr, args.batch_size, device, accuracy)
        report["train_seconds"] = round(time.time() - start)
        preds = predict_logits(model, items["test"], device)
        majority = Counter(c["label"] for c in items["train"]).most_common(1)[0][0]
        for source in ("text", "ocr"):
            chosen = [(c, l) for c, l in preds if c["doc"]["source"] == source]
            report[f"test_{source}"] = {"n": len(chosen),
                                        "accuracy": round(sum(int(l.argmax()) == c["label"] for c, l in chosen) / max(len(chosen), 1), 4),
                                        "majority_baseline": round(sum(c["label"] == majority for c, _ in chosen) / max(len(chosen), 1), 4)}
        report["classes"] = classes
        report["train_counts"] = dict(counts)
        wrong = [(c["doc"]["docid"], c["doc"]["source"], classes[c["label"]], classes[int(l.argmax())]) for c, l in preds if int(l.argmax()) != c["label"]]
        report["test_wrong"] = wrong[:40]
    else:
        aligned = Counter()
        for doc in docs:
            text, ids, offsets = docmodel.encode(tokenizer, doc["first"], doc["last"])
            found = spans(doc, text)
            for field, span in found.items():
                aligned[field] += span is not None
            tags = [0] * len(ids)
            for field, span in found.items():
                if not span:
                    continue
                inside = [i for i, (a, b) in enumerate(offsets) if b > a and a < span[1] and b > span[0]]
                for k, i in enumerate(inside):
                    tags[i] = LABELS.index(f"{'B' if k == 0 else 'I'}-{field}")
            item = {"ids": ids, "tags": tags, "offsets": offsets, "text": text, "doc": doc, "found": found}
            part = part_of[doc["docid"]]
            if part != "train" or (found["number"] and found["date"]):
                items[part].append(item)
        report["aligned"] = {f: f"{n}/{len(docs)}" for f, n in aligned.items()}
        model = AutoModelForTokenClassification.from_pretrained(args.base, num_labels=len(LABELS))

        def field_score(model, val):
            preds = predict_logits(model, val, device)
            hits = total = 0
            for c, l in preds:
                got = extract(c, l)
                for f in FIELDS:
                    if c["found"][f]:
                        total += 1
                        hits += same(got.get(f, ""), c["text"][c["found"][f][0]:c["found"][f][1]])
            return hits / max(total, 1)

        start = time.time()
        report["val_best"] = train(model, items["train"], items["val"], args.epochs, args.lr, args.batch_size, device, field_score)
        report["train_seconds"] = round(time.time() - start)
        preds = predict_logits(model, items["test"], device)
        for source in ("text", "ocr"):
            chosen = [(c, l) for c, l in preds if c["doc"]["source"] == source]
            result = {"n": len(chosen)}
            for f in FIELDS:
                truth = lambda c: c["doc"]["meta"].get({"number": "number", "date": "date", "summary": "summary", "signer": "signer"}[f], "")
                ok = rule_ok = 0
                for c, l in chosen:
                    got = extract(c, l).get(f, "")
                    rule = rule_fields(c["text"]).get(f, "")
                    if f == "date":
                        ok += to_date(got) == truth(c)
                        rule_ok += to_date(rule) == truth(c)
                    else:
                        ok += same(got, truth(c))
                        rule_ok += same(rule, truth(c))
                result[f] = round(ok / max(len(chosen), 1), 4)
                if f in ("number", "date"):
                    result[f"{f}_rule_baseline"] = round(rule_ok / max(len(chosen), 1), 4)
            report[f"test_{source}"] = result
        examples = []
        for c, l in preds[:12]:
            got = extract(c, l)
            examples.append({"docid": c["doc"]["docid"], "source": c["doc"]["source"],
                             **{f: [got.get(f, ""), c["doc"]["meta"].get(f, "")] for f in FIELDS}})
        report["test_examples"] = examples
    save(args, model, tokenizer, report)


def save(args, model, tokenizer, report: dict) -> None:
    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out)
    tokenizer.save_pretrained(args.out)
    (args.out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k not in ("test_wrong", "test_examples")}, ensure_ascii=False, indent=1))


def min_confidence(preds: list, target: float) -> float:
    """Ngưỡng nhỏ nhất mà các dự đoán có độ tin cậy từ đó trở lên đúng ít nhất target."""
    scored = sorted(((float(torch.softmax(l, -1).max()), int(l.argmax()) == c["label"]) for c, l in preds), reverse=True)
    best, hits = 1.0, 0
    for k, (confidence, ok) in enumerate(scored, 1):
        hits += ok
        if hits / k >= target:
            best = confidence
    return round(best, 4)


def train_abstract(args, tokenizer, device):
    meta = []
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if row.get("summary", "").strip() and row.get("type"):
            meta.append(row)
    known = json.loads((args.folder / "split.json").read_text(encoding="utf-8"))
    part_of = {docid: name for name, ids in known.items() for docid in ids}
    for row in meta:
        if row["docid"] not in part_of:
            bucket = zlib.crc32(row["docid"].encode()) % 100
            part_of[row["docid"]] = "test" if bucket < 15 else "val" if bucket < 25 else "train"
    counts = Counter(r["type"] for r in meta if part_of[r["docid"]] == "train")
    classes = sorted(t for t, n in counts.items() if n >= MIN_DOCS) + ["Khác"]
    items = {"train": [], "val": [], "test": []}
    for row in meta:
        _, ids, _ = docmodel.encode(tokenizer, row["summary"], "")
        label = classes.index(row["type"]) if row["type"] in classes else len(classes) - 1
        items[part_of[row["docid"]]].append({"ids": ids, "label": label, "docid": row["docid"]})
    model = AutoModelForSequenceClassification.from_pretrained(BASE, num_labels=len(classes))

    def accuracy(model, val):
        preds = predict_logits(model, val, device)
        return sum(int(l.argmax()) == c["label"] for c, l in preds) / max(len(preds), 1)

    start = time.time()
    report = {"task": "abstract", "docs": len(meta), "classes": classes, "train_counts": dict(counts)}
    report["val_best"] = train(model, items["train"], items["val"], args.epochs, args.lr, args.batch_size, device, accuracy)
    report["train_seconds"] = round(time.time() - start)
    report["min_confidence"] = min_confidence(predict_logits(model, items["val"], device), TARGET_PRECISION)
    preds = predict_logits(model, items["test"], device)
    kept = [(c, l) for c, l in preds if float(torch.softmax(l, -1).max()) >= report["min_confidence"]]
    report["test"] = {"n": len(preds), "accuracy": round(sum(int(l.argmax()) == c["label"] for c, l in preds) / max(len(preds), 1), 4),
                      "answered": len(kept), "answered_accuracy": round(sum(int(l.argmax()) == c["label"] for c, l in kept) / max(len(kept), 1), 4)}
    return model, report


if __name__ == "__main__":
    main()
