"""Chấm gợi ý lĩnh vực của trat-classify trên tập test của cổng văn bản Chính phủ (issue #17).

    python -m scripts.bench_field datasets/docs/fields.jsonl --model model/field/field-e5-small-v1 \
        --out experiments/scores/field_bench.json

Tập test, calib và ba loại ca chấm (full: mọi lĩnh vực của cổng; sub: tên đúng cùng 1-7 tên khác; open: 2-8 tên đều
sai, trả lời đúng là null) ở trat/fieldeval.py. Bốn cột:
- keyword: tỷ lệ cặp tiếng của tên có trong trích yếu, không cần model.
- e5: multilingual-e5-small chưa train.
- finetuned: model --model; ngưỡng là min_cosine trong report.json của nó.
- classify: server.provider.suggest_field như máy chủ chạy: luật tên nằm trong trích yếu, rồi model với ngưỡng.
keyword và e5 không có ngưỡng sẵn, nên ngưỡng chọn trên calib theo cùng cách scripts.train_field chọn min_cosine.
Cuối cùng đo thời gian một lần suggest_field trên CPU với danh sách 2, 8 và 51 tên.
"""
import argparse
import json
import statistics
import time
from pathlib import Path

import torch

from server import provider
from trat import fieldeval
from trat.fieldmodel import FieldModel, name_hits
from trat.provenance import snapshot

BASE = Path("model/embed/intfloat__multilingual-e5-small")


def matrix_scores(folder: Path, rows: list[dict], labels: list[str]):
    matrix = FieldModel().scores(folder, [r["summary"] for r in rows], labels)
    column = {label: j for j, label in enumerate(labels)}
    return lambda index, name: matrix[index][column[name]]


def evaluate(data: dict, labels: list[str], scorer, threshold: float | None) -> dict:
    """scorer(rows) trả hàm điểm; threshold None thì chọn trên calib."""
    source = "report.json"
    if threshold is None:
        calib = fieldeval.predictions(data["calib"], fieldeval.cases(data["calib"], labels, seed=5), scorer(data["calib"]))
        threshold, source = fieldeval.pick_threshold(calib), "calib"
    test = fieldeval.predictions(data["test"], fieldeval.cases(data["test"], labels), scorer(data["test"]))
    return {"threshold_from": source, "top1": fieldeval.top1(test), "at_threshold": fieldeval.at_threshold(test, threshold)}


def classify_column(data: dict, labels: list[str]) -> dict:
    """Gọi provider.suggest_field cho từng ca; ca có gợi ý mang điểm 1, ca null mang điểm -1, rồi chấm ở ngưỡng 0."""
    rows = data["test"]
    preds, by_rule = [], 0
    for kind, index, catalog in fieldeval.cases(rows, labels):
        got = provider.suggest_field(rows[index]["summary"], "", catalog)
        gold = set(rows[index]["fields"])
        if got and got["confidence"] == 0.9 and got["reason"].startswith("Trích yếu có tên"):
            by_rule += 1
        preds.append({"kind": kind, "k": len(catalog), "pred": got and got["value"], "score": 1.0 if got else -1.0,
                      "ok": bool(got) and got["value"] in gold, "gold_in": bool(gold & set(catalog))})
    return {"at_threshold": fieldeval.at_threshold(preds, 0.0), "answered_by_name_rule": round(by_rule / len(preds), 4)}


def latency(labels: list[str]) -> dict:
    """Mili giây cho một lần suggest_field, bỏ lần đầu (nạp model). "names_cached": vector tên đã có từ request trước,
    như khi cơ quan gửi lại cùng danh sách; "names_new": phải mã hoá cả danh sách."""
    catalogs = {"2": ["Tín dụng", "Kế toán"],
                "8": ["Tín dụng", "Kế toán", "Nhân sự", "Công nghệ thông tin", "Pháp chế", "Thanh toán", "Ngân quỹ",
                      "Hành chính"],
                "51": labels}
    # trích yếu không chứa tên nào trong ba danh sách, để lần nào cũng đi tới model chứ không dừng ở luật tên
    abstract = "Hướng dẫn hạch toán chi phí dự phòng rủi ro năm 2026"
    assert not any(name_hits(abstract, c) for c in catalogs.values())
    provider.suggest_field(abstract, "", catalogs["2"])
    out = {}
    for size, catalog in catalogs.items():
        for mode in ("names_new", "names_cached"):
            times = []
            for _ in range(20):
                if mode == "names_new":
                    provider.field_model.names.clear()
                started = time.perf_counter()
                provider.suggest_field(abstract, "", catalog)
                times.append((time.perf_counter() - started) * 1000)
            out[f"k{size}_{mode}"] = {"median": round(statistics.median(times), 1), "p90": round(sorted(times)[17], 1)}
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("--model", type=Path, required=True, help="thư mục model do scripts.train_field ghi")
    parser.add_argument("--base", type=Path, default=BASE, help="e5-small chưa train để so")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--threads", type=int, default=6)
    args = parser.parse_args()
    torch.set_num_threads(args.threads)
    provider.field_dir = lambda: args.model
    data = fieldeval.load(args.data)
    labels = data["labels"]
    settings = json.loads((args.model / "report.json").read_text(encoding="utf-8"))
    report = {"data": str(args.data), "model": str(args.model), "labels": len(labels),
              "sizes": {"calib": len(data["calib"]), "test": len(data["test"]), "dropped_duplicates": data["dropped"]}}
    started = time.time()
    report["keyword"] = evaluate(data, labels, lambda rows: lambda i, name: fieldeval.keyword_score(rows[i]["summary"], name), None)
    report["e5"] = evaluate(data, labels, lambda rows: matrix_scores(args.base, rows, labels), None)
    report["finetuned"] = evaluate(data, labels, lambda rows: matrix_scores(args.model, rows, labels), settings["min_cosine"])
    report["classify"] = classify_column(data, labels)
    report["latency_ms"] = latency(labels)
    report["seconds"] = round(time.time() - started)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"test {len(data['test'])} văn bản, {len(labels)} lĩnh vực, calib {len(data['calib'])}")
    print(f"{'cột':10} {'full':>6} {'sub':>6} {'ngưỡng':>7} {'mixed':>6} {'sub trả':>7} {'sub đúng/trả':>12} {'open trả':>8}")
    for name in ("keyword", "e5", "finetuned", "classify"):
        part = report[name]
        top = part.get("top1", {})
        at = part["at_threshold"]
        print(f"{name:10} {top.get('full') or '':>6} {top.get('sub') or '':>6} {at['threshold']:>7} {at['mixed']:>6} "
              f"{at['sub_answered']:>7} {at['sub_precision']:>12} {at['open_answered']:>8}")
    for name in ("keyword", "e5", "finetuned"):
        print(name, "sub theo k", report[name]["top1"]["sub_by_k"])
    print("classify: tỷ lệ ca trả bằng luật tên trong trích yếu", report["classify"]["answered_by_name_rule"])
    print("latency_ms", json.dumps(report["latency_ms"]))


if __name__ == "__main__":
    main()
