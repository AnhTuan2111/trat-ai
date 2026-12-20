"""Chấm trat-search (issue #63) trên các câu hỏi tra cứu viết tay ở datasets/search.

Mỗi dòng của test.jsonl, dev.jsonl là một câu hỏi, ngày hôm nay và đáp án viết tay theo khuôn Search của hệ thống:
kind, filters [{key, value}], keywords, fullText. Danh sách tiêu chí (đơn vị, loại văn bản, độ khẩn của một cơ quan mẫu)
ở criteria.json. Câu hỏi và đáp án do người viết trước khi viết luật; luật chỉ chỉnh theo dev, không theo test.

Điểm:
    exact      câu đúng hết cả bốn phần
    kind       loại sổ văn bản đúng
    filters    precision, recall của từng bộ lọc (key và value; tên cơ quan, người ký so sau khi bỏ dấu, viết thường)
    keywords   từ khoá đúng sau khi bỏ dấu, viết thường, gộp dấu cách (cả hai cùng null cũng tính đúng)
    fullText   đúng sai

    python -m scripts.bench_search --split test --out experiments/scores/search_scores_v1.json
"""
import argparse
import json
import time
from datetime import date
from pathlib import Path

from trat.search import fold, parse
from trat.provenance import snapshot

DATA = Path("datasets/search")


def norm_filter(item: dict) -> tuple[str, str]:
    return item["key"], " ".join(fold(str(item["value"])).split())


def norm_words(text: str | None) -> str | None:
    return " ".join(fold(text).replace(",", " ").split()) if text else None


def score(rows: list[dict], criteria: list[dict], show: bool = False) -> dict:
    tally = {"exact": 0, "kind": 0, "keywords": 0, "fullText": 0, "tp": 0, "fp": 0, "fn": 0}
    started = time.time()
    misses = []
    for row in rows:
        got = parse(row["q"], date.fromisoformat(row["today"]), criteria)
        want = row["expected"]
        g, w = {norm_filter(x) for x in got["filters"]}, {norm_filter(x) for x in want["filters"]}
        ok = {"kind": got["kind"] == want["kind"], "keywords": norm_words(got["keywords"]) == norm_words(want["keywords"]),
              "fullText": got["fullText"] == want["fullText"], "filters": g == w}
        for key in ("kind", "keywords", "fullText"):
            tally[key] += ok[key]
        tally["tp"] += len(g & w)
        tally["fp"] += len(g - w)
        tally["fn"] += len(w - g)
        tally["exact"] += all(ok.values())
        if not all(ok.values()):
            misses.append({"q": row["q"], "got": got, "want": want})
    n = len(rows)
    out = {"questions": n, "exact": round(tally["exact"] / n, 4), "kind": round(tally["kind"] / n, 4),
           "filter_precision": round(tally["tp"] / max(tally["tp"] + tally["fp"], 1), 4),
           "filter_recall": round(tally["tp"] / max(tally["tp"] + tally["fn"], 1), 4),
           "keywords": round(tally["keywords"] / n, 4), "fullText": round(tally["fullText"] / n, 4),
           "counts": tally, "ms_per_question": round((time.time() - started) * 1000 / max(n, 1), 2)}
    if show:
        for miss in misses:
            print(json.dumps(miss, ensure_ascii=False))
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--split", default="dev")
    parser.add_argument("--show", action="store_true", help="in các câu sai")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    criteria = json.loads((args.data / "criteria.json").read_text(encoding="utf-8"))["criteria"]
    rows = [json.loads(line) for line in (args.data / f"{args.split}.jsonl").open(encoding="utf-8")]
    report = {"split": args.split, **score(rows, criteria, args.show)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
