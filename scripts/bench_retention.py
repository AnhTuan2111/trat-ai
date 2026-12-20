"""Chấm trat-retention trên bộ nhãn tự gắn ở datasets/retention.

periods.json là 321 mục của Bảng thời hạn lưu trữ trong Văn bản hợp nhất 88/2026/VBHN-NHNN (mục 256 đã bị thay thế nên
bỏ), tôi tách từ tệp PDF rồi đọc lại từng dòng. docs.json là văn bản công khai trong datasets/docs; labels.tsv mỗi dòng
là số ca, mục đúng nhất, các mục chấp nhận được, tôi tự đọc trích yếu rồi tra bảng mà ghi. Ca 0-44 là thông tư, quyết
định của Ngân hàng Nhà nước; ca 80-124 là văn bản của Chính phủ, chỉ khớp mục chung theo hình thức.

Hai cách gửi mục:
    qlvb  80 mục đầu bảng theo thứ tự, như hệ thống đang gửi; mục đúng nằm sau vị trí 80 thì không chọn được
    all   cả bảng

Điểm theo từng nhóm: primary là chọn đúng mục đúng nhất, ok là chọn một mục chấp nhận được.

    python -m scripts.bench_retention --mode qlvb --out experiments/scores/retention_scores_v1.json
"""
import argparse
import json
import time
from pathlib import Path

from trat import retention
from trat.provenance import snapshot
from trat.relatedmodel import RELATED_DIR, RelatedModel

DATA = Path("datasets/retention")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--model", type=Path, default=RELATED_DIR)
    parser.add_argument("--mode", choices=("qlvb", "all"), default="qlvb")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    periods = json.loads((args.data / "periods.json").read_text(encoding="utf-8"))
    docs = {d["case"]: d["doc"] for d in json.loads((args.data / "docs.json").read_text(encoding="utf-8"))}
    labels = {}
    for line in (args.data / "labels.tsv").open(encoding="utf-8"):
        case, primary, ok = (line.rstrip("\n").split("\t") + [""])[:3]
        labels[int(case)] = (primary, {primary, *[x for x in ok.split(",") if x]})
    sent = periods[:80] if args.mode == "qlvb" else periods
    model = RelatedModel()
    groups: dict[str, dict] = {}
    rows, started = [], time.time()
    for case, (primary, ok) in sorted(labels.items()):
        doc = docs[case]
        special = [i for i, p in enumerate(sent) if not retention.is_general(p)]
        got = model.scores(args.model, retention.query(doc), [retention.period_text(sent[i]) for i in special])
        scores = [0.0] * len(sent)
        for i, s in zip(special, got):
            scores[i] = s
        pick = retention.choose(doc, sent, scores)["id"]
        group = "nhnn" if case < 45 else "gov"
        g = groups.setdefault(group, {"cases": 0, "primary": 0, "ok": 0, "reachable": 0})
        g["cases"] += 1
        g["primary"] += pick == primary
        g["ok"] += pick in ok
        g["reachable"] += any(p["id"] in ok for p in sent)
        rows.append({"case": case, "pick": pick, "primary": primary})
    report = {"mode": args.mode, "periods_sent": len(sent), "groups": groups,
              "s_per_case": round((time.time() - started) / len(labels), 2)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "rows": rows, "model": str(args.model), "env": snapshot()},
                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
