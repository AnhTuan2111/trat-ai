"""Chấm trat-route (issue #64) trên bộ nhãn tự gắn ở datasets/route.

units.json là 12 phòng của một ngân hàng thương mại mẫu, chức năng nhiệm vụ tôi tự viết; cases.jsonl là văn bản công
khai trong datasets/docs (trích yếu, cơ quan ban hành, loại), mỗi văn bản tôi đọc rồi ghi phòng chủ trì và phòng phối
hợp nếu có. Văn bản không liên quan tới một ngân hàng thương mại thì không đưa vào. Bộ dev dùng để chọn cách làm, bộ
test chỉ chấm.

Điểm:
    top1          mục đầu là phòng chủ trì
    top3          phòng chủ trì nằm trong ba mục trả về
    gold_in_top3  số phòng (chủ trì và phối hợp) nằm trong ba mục trả về, trên tổng số phòng đã gắn

    python -m scripts.bench_route --split test --out experiments/scores/route_scores_v2.json
    python -m scripts.bench_route --split test --cross     # cross-encoder của trat-related, bản trước, để so
"""
import argparse
import json
import time
from pathlib import Path

from trat.provenance import snapshot
from trat.relatedmodel import RELATED_DIR, RelatedModel
from trat.route import candidate_text, choose, doc_text
from trat.routemodel import ROUTE_DIR, RouteModel

DATA = Path("datasets/route")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--model", type=Path)
    parser.add_argument("--cross", action="store_true", help="chấm bằng cross-encoder của trat-related như bản v1")
    parser.add_argument("--split", default="test")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    units = json.loads((args.data / "units.json").read_text(encoding="utf-8"))
    cases = [json.loads(line) for line in (args.data / "cases.jsonl").open(encoding="utf-8")]
    cases = [c for c in cases if c["split"] == args.split]
    model = RelatedModel() if args.cross else RouteModel()
    args.model = args.model or (RELATED_DIR if args.cross else ROUTE_DIR)
    top1 = top3 = found = total = 0
    started = time.time()
    for case in cases:
        scores = model.scores(args.model, doc_text(case["doc"]), [candidate_text(u) for u in units])
        ids = [item["id"] for item in choose(units, scores, [])]
        gold = {case["primary"], *case["coordinate"]}
        top1 += ids[0] == case["primary"]
        top3 += case["primary"] in ids
        found += len(gold & set(ids))
        total += len(gold)
    n = len(cases)
    report = {"split": args.split, "cases": n, "top1": round(top1 / n, 4), "top3": round(top3 / n, 4),
              "gold_in_top3": round(found / total, 4), "counts": {"top1": top1, "top3": top3, "found": found,
                                                                    "gold": total},
              "s_per_case": round((time.time() - started) / n, 2)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "model": str(args.model), "env": snapshot()}, ensure_ascii=False,
                                       indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
