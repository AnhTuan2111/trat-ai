"""Chấm model văn bản liên quan (trat-related, issue #62) trên các ca gắn nhãn tay ở datasets/related.

Mỗi ca là một văn bản truy vấn cùng tối đa 12 ứng viên, dựng như hệ thống quản lý văn bản dựng: văn bản có trích yếu
giống nhất theo pg_trgm similarity trên 0,08, trong vòng hai năm, bỏ văn bản đã được nhắc số ký hiệu. Nhãn của từng cặp
do người đọc gắn tay: 0 không liên quan, R cùng vụ việc hay chủ đề cụ thể, B căn cứ, P trả lời, X thay thế, A sửa đổi,
U không chắc (bỏ khỏi điểm). Văn bản truy vấn chia train, val, test theo datasets/docs/split.json.

Điểm:
    ap         average precision trên mọi cặp, không cần ngưỡng
    precision  tỉ lệ ứng viên được chọn mà liên quan, chọn theo ngưỡng min_score trong report.json, tối đa 5 mỗi ca
    recall     tỉ lệ cặp liên quan được chọn (ca có hơn 5 cặp liên quan thì không chọn đủ được)
    no_related ca không có ứng viên nào liên quan mà model cũng không chọn ứng viên nào

    python -m scripts.bench_related --model model/related/related-bge-m3-v1 --split test --out experiments/scores/related_v1.json
"""
import argparse
import json
import time
from pathlib import Path

from trat.provenance import snapshot
from trat.relatedmodel import RelatedModel, doc_text

DATA = Path("datasets/related")
POSITIVE = set("RBPXA")
MAX_ITEMS = 5


def load(folder: Path, split: str) -> tuple[list[dict], dict]:
    cases = [json.loads(line) for line in (folder / f"cases_{split}.jsonl").open(encoding="utf-8")]
    labels = {}
    for line in (folder / f"labels_{split}.tsv").open(encoding="utf-8"):
        qid, cid, label = line.rstrip("\n").split("\t")
        labels[(qid, cid)] = label  # dòng sau ghi đè dòng trước
    return [c for c in cases if all((c["qid"], x["id"]) in labels for x in c["candidates"])], labels


def query_text(case: dict) -> str:
    return doc_text(case["doc"].get("abstract"), case["doc"].get("issuingOrg"))


def candidate_texts(case: dict) -> list[str]:
    return [doc_text(x.get("abstract"), x.get("org")) for x in case["candidates"]]


def evaluate(cases: list[dict], labels: dict, scored: list[list[float]], threshold: float | None = None) -> dict:
    """AP trên mọi cặp; có ngưỡng thì thêm precision, recall khi chọn tối đa 5 ứng viên từ ngưỡng trở lên."""
    pairs = [(i, s, labels[(c["qid"], x["id"])]) for i, (c, row) in enumerate(zip(cases, scored))
             for x, s in zip(c["candidates"], row)]
    known = sorted(((s, l in POSITIVE) for _, s, l in pairs if l != "U"), key=lambda p: -p[0])
    positives = sum(p for _, p in known)
    hits, ap = 0, 0.0
    for rank, (_, positive) in enumerate(known, 1):
        if positive:
            hits += 1
            ap += hits / rank
    out = {"cases": len(cases), "pairs": len(known), "positives": positives, "ap": round(ap / max(positives, 1), 4)}
    if threshold is None:
        return out
    tp = fp = empty_ok = empty = 0
    for case, row in zip(cases, scored):
        case_labels = [labels[(case["qid"], x["id"])] for x in case["candidates"]]
        chosen = sorted((i for i, s in enumerate(row) if s >= threshold), key=lambda i: -row[i])[:MAX_ITEMS]
        tp += sum(case_labels[i] in POSITIVE for i in chosen)
        fp += sum(case_labels[i] == "0" for i in chosen)
        if not any(l in POSITIVE for l in case_labels):
            empty += 1
            empty_ok += not any(case_labels[i] == "0" for i in chosen)
    precision, recall = tp / max(tp + fp, 1), tp / max(positives, 1)
    out.update({"threshold": threshold, "chosen": tp + fp, "precision": round(precision, 4), "recall": round(recall, 4),
                "f1": round(2 * precision * recall / max(precision + recall, 1e-9), 4),
                "no_related": f"{empty_ok}/{empty}"})
    return out


def best_threshold(cases: list[dict], labels: dict, scored: list[list[float]]) -> float:
    """Ngưỡng cho F1 cao nhất; dùng trên tập val để chọn min_score, không dùng trên test. Val nhỏ nên nhiều ngưỡng liền
    nhau cho cùng F1; lấy ngưỡng ở giữa dải ấy, vì ngưỡng ở mép dải dễ lệch khi gặp văn bản mới."""
    marks = sorted({round(s, 3) for row in scored for s in row})
    f1 = {t: evaluate(cases, labels, scored, t)["f1"] for t in marks}
    top = [t for t in marks if f1[t] == max(f1.values())]
    return top[len(top) // 2]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--model", type=Path, required=True, help="thư mục model, có report.json chứa min_score")
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--split", default="test")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--release", type=Path, help="ghi thêm tệp điểm theo dạng --scores của scripts.release")
    parser.add_argument("--tune", action="store_true", help="chọn lại min_score trên tập đang chấm (chỉ dùng với val) "
                        "và ghi vào report.json của model")
    args = parser.parse_args()
    cases, labels = load(args.data, args.split)
    model = RelatedModel()
    started = time.time()
    scored = [model.scores(args.model, query_text(c), candidate_texts(c)) for c in cases]
    seconds = (time.time() - started) / max(len(cases), 1)
    threshold = model.settings(args.model).get("min_score")
    if args.tune:
        threshold = best_threshold(cases, labels, scored)
        path = args.model / "report.json"
        settings = json.loads(path.read_text(encoding="utf-8"))
        settings["min_score"] = threshold
        settings["val"] = evaluate(cases, labels, scored, threshold)
        path.write_text(json.dumps(settings, ensure_ascii=False, indent=1), encoding="utf-8")
    report = {"model": str(args.model), "split": args.split, **evaluate(cases, labels, scored, threshold),
              "seconds_per_case": round(seconds, 2)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    if args.release and "precision" in report:
        hit = round(report["precision"] * report["chosen"])
        rows = [{"name": "Gợi ý đúng", "value": report["precision"],
                 "detail": f"{hit}/{report['chosen']} gợi ý là văn bản liên quan, {report['cases']} văn bản {args.split}"},
                {"name": "Bắt được văn bản liên quan", "value": report["recall"],
                 "detail": f"{hit}/{report['positives']} cặp liên quan; mỗi văn bản gợi ý tối đa {MAX_ITEMS}"},
                {"name": "Xếp hạng (AP)", "value": report["ap"], "detail": f"{report['pairs']} cặp gắn tay, không cần ngưỡng"}]
        args.release.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
