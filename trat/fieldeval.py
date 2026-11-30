"""Dữ liệu và cách chấm cho model lĩnh vực (issue #17), dùng chung cho scripts.train_field và scripts.bench_field.

Dữ liệu là datasets/docs/fields.jsonl do scripts.gov_docs fields ghi: trích yếu kèm các lĩnh vực cổng văn bản Chính phủ
gắn cho văn bản đó.

Chia theo docid (mã băm MD5): 1/5 làm test; 1/4 của một phần năm khác (5% tổng số) làm calib, phần giữ lại khỏi train
để chọn ngưỡng min_cosine; còn lại là train. Trích yếu test trùng với train hay calib (so sau khi bỏ dấu, bỏ ký tự lạ)
bị bỏ khỏi test, trích yếu calib trùng với train bị bỏ khỏi calib: cổng có nhiều văn bản cùng một trích yếu ("Về việc
...") nên không bỏ thì điểm test đẹp hơn thực tế.

Một văn bản sinh ra ba ca chấm, mỗi ca là một danh sách lĩnh vực như cơ quan gửi kèm:
- full: mọi lĩnh vực của cổng.
- sub: lĩnh vực đúng cùng k-1 lĩnh vực khác lấy ngẫu nhiên, k từ 2 tới 8, cỡ danh sách của một cơ quan.
- open: k lĩnh vực đều sai; trả lời đúng là null, nên ca này đo số lần model gợi ý bừa.
Model gợi ý tên có điểm cao nhất khi điểm đó từ ngưỡng trở lên, không thì null.
"""
import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

from trat.fieldmodel import words

MIN_DOCS = 30
MAX_FIELDS = 3


def split_of(docid: str) -> str:
    number = int(hashlib.md5(str(docid).encode()).hexdigest(), 16)
    if number % 5 == 0:
        return "test"
    return "calib" if number % 5 == 1 and (number // 5) % 4 == 0 else "train"


def clean(rows: list[dict], min_docs: int = MIN_DOCS) -> tuple[list[dict], list[str]]:
    """Bỏ "Lĩnh vực khác" (không nói lên văn bản thuộc về đâu), nhãn ghép có dấu phẩy ("Báo chí, Viễn thông", cổng
    dùng song song với các nhãn đơn), nhãn dưới min_docs văn bản; bỏ văn bản không còn nhãn hay còn hơn MAX_FIELDS nhãn
    (văn bản gắn nhiều lĩnh vực thường là văn bản chung chung)."""
    for row in rows:
        row["fields"] = [f for f in row["fields"] if "Lĩnh vực khác" not in f and "," not in f]
    count = Counter(f for row in rows for f in row["fields"])
    keep = {f for f, n in count.items() if n >= min_docs}
    rows = [dict(row, fields=[f for f in row["fields"] if f in keep]) for row in rows]
    rows = [row for row in rows if row["fields"] and len(row["fields"]) <= MAX_FIELDS and row.get("summary", "").strip()]
    return rows, sorted(keep)


def load(path: Path, min_docs: int = MIN_DOCS) -> dict:
    """{"labels", "train", "calib", "test", "dropped"}: các phần đã chia và đã bỏ trùng."""
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    rows, labels = clean(rows, min_docs)
    parts = {name: [r for r in rows if split_of(r["docid"]) == name] for name in ("train", "calib", "test")}
    norm = lambda text: words(text).strip()
    seen = {norm(r["summary"]) for r in parts["train"]}
    calib = [r for r in parts["calib"] if norm(r["summary"]) not in seen]
    seen |= {norm(r["summary"]) for r in calib}
    test = [r for r in parts["test"] if norm(r["summary"]) not in seen]
    dropped = {"calib": len(parts["calib"]) - len(calib), "test": len(parts["test"]) - len(test)}
    return {"labels": labels, "train": parts["train"], "calib": calib, "test": test, "dropped": dropped}


def balance(rows: list[dict], cap: int, seed: int = 0) -> list[dict]:
    """Mỗi lĩnh vực tối đa cap văn bản: vài lĩnh vực lớn (Tài chính, Hành chính) chiếm phần lớn cổng, train hết thì model
    nghiêng về chúng; cap nhỏ cũng giữ thời gian train trên CPU trong khoảng nửa giờ."""
    rows = list(rows)
    random.Random(seed).shuffle(rows)
    used, out = Counter(), []
    for row in rows:
        if any(used[f] < cap for f in row["fields"]):
            out.append(row)
            used.update(row["fields"])
    return out


def cases(rows: list[dict], labels: list[str], seed: int = 0) -> list[tuple[str, int, list[str]]]:
    """(loại ca, chỉ số văn bản, danh sách lĩnh vực) theo ba loại ở đầu tệp."""
    rng = random.Random(seed)
    out = []
    for index, row in enumerate(rows):
        gold = set(row["fields"])
        others = [label for label in labels if label not in gold]
        k = rng.randint(2, 8)
        sub = rng.sample(others, min(k - 1, len(others))) + [rng.choice(row["fields"])]
        rng.shuffle(sub)
        out += [("full", index, list(labels)), ("sub", index, sub), ("open", index, rng.sample(others, min(k, len(others))))]
    return out


def predictions(rows, items, score_of) -> list[dict]:
    """score_of(chỉ số văn bản, tên) là điểm của một tên; điểm không phụ thuộc các tên khác trong danh sách, nên tính
    một lần cho mọi lĩnh vực rồi tra lại cho từng ca."""
    out = []
    for kind, index, catalog in items:
        scores = [score_of(index, name) for name in catalog]
        best = max(range(len(catalog)), key=scores.__getitem__)
        gold = set(rows[index]["fields"])
        out.append({"kind": kind, "k": len(catalog), "pred": catalog[best], "score": scores[best],
                    "ok": catalog[best] in gold, "gold_in": bool(gold & set(catalog))})
    return out


def at_threshold(preds: list[dict], threshold: float) -> dict:
    """Điểm khi chỉ gợi ý lúc điểm cao nhất từ threshold trở lên. mixed: tỷ lệ ca sub và open xử lý đúng (gợi ý đúng
    tên, hay trả null khi danh sách không có tên đúng)."""
    def part(kind):
        return [p for p in preds if p["kind"] == kind]

    sub, opn, full = part("sub"), part("open"), part("full")
    answered = lambda ps: [p for p in ps if p["score"] >= threshold]
    right = sum(p["ok"] for p in answered(sub + opn)) + sum(not p["gold_in"] for p in sub + opn if p["score"] < threshold)
    rate = lambda a, b: round(a / b, 4) if b else None
    return {"threshold": round(threshold, 4), "mixed": rate(right, len(sub + opn)),
            "sub_answered": rate(len(answered(sub)), len(sub)),
            "sub_precision": rate(sum(p["ok"] for p in answered(sub)), len(answered(sub))),
            "sub_right": rate(sum(p["ok"] for p in answered(sub)), len(sub)),
            "open_answered": rate(len(answered(opn)), len(opn)),
            "full_answered": rate(len(answered(full)), len(full)),
            "full_precision": rate(sum(p["ok"] for p in answered(full)), len(answered(full)))}


def top1(preds: list[dict]) -> dict:
    """Tỷ lệ tên điểm cao nhất là tên đúng, chưa xét ngưỡng; sub tách theo cỡ danh sách k."""
    out = {}
    for kind in ("full", "sub"):
        ps = [p for p in preds if p["kind"] == kind]
        out[kind] = round(sum(p["ok"] for p in ps) / len(ps), 4) if ps else None
    by_k: dict[int, list] = {}
    for p in preds:
        if p["kind"] == "sub":
            by_k.setdefault(p["k"], []).append(p["ok"])
    out["sub_by_k"] = {str(k): round(sum(v) / len(v), 3) for k, v in sorted(by_k.items())}
    return out


def pick_threshold(preds: list[dict]) -> float:
    """Ngưỡng cho mixed cao nhất, dò trên các điểm có trong preds (lấy 200 mốc chia đều)."""
    values = sorted({round(p["score"], 4) for p in preds})
    grid = sorted({values[int(i * (len(values) - 1) / 200)] for i in range(201)}) if values else [0.0]
    return max(grid, key=lambda t: (at_threshold(preds, t)["mixed"], -t))


def confidence_table(preds: list[dict], threshold: float, steps: int = 8) -> list[list[float]]:
    """[[cosine từ, tỷ lệ gợi ý đúng]]: trên các ca sub và open, trong các lần gợi ý có điểm từ mốc đó trở lên, bao nhiêu
    phần là tên đúng. Máy chủ lấy số này làm độ tin cậy, vì cosine thô của e5 dồn trong khoảng 0,3-0,8 nên không đọc
    thẳng thành xác suất được."""
    answered = sorted(p["score"] for p in preds if p["kind"] in ("sub", "open") and p["score"] >= threshold)
    if not answered:
        return []
    marks = sorted({threshold} | {answered[int(i * (len(answered) - 1) / steps)] for i in range(1, steps)})
    table = []
    for mark in marks:
        chosen = [p for p in preds if p["kind"] in ("sub", "open") and p["score"] >= mark]
        table.append([round(mark, 4), round(sum(p["ok"] for p in chosen) / len(chosen), 3)])
    # tỷ lệ phải tăng theo cosine; mốc cao ít ca có thể lệch xuống, thì lấy tỷ lệ của mốc ngay dưới
    for i in range(1, len(table)):
        table[i][1] = max(table[i][1], table[i - 1][1])
    return table


# ---- mốc so sánh không cần model

STOP = {"va", "linh", "vuc", "khac", "cac", "cua", "nha", "nuoc"}


def keyword_score(abstract: str, name: str) -> float:
    """Tỷ lệ cặp tiếng liền nhau của tên (tên một tiếng thì từng tiếng) có trong trích yếu, so sau khi bỏ dấu. Tên ghép
    ("Y tế - Sức khỏe") lấy phần khớp nhiều nhất."""
    syllables = words(abstract).split()
    present = set(syllables) | {" ".join(pair) for pair in zip(syllables, syllables[1:])}
    best = 0.0
    for part in re.split(r"[,;/\-]| và ", name):
        tokens = [t for t in words(part).split() if t not in STOP]
        grams = [" ".join(pair) for pair in zip(tokens, tokens[1:])] or tokens
        if grams:
            best = max(best, sum(g in present for g in grams) / len(grams))
    return best
