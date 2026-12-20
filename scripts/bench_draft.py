"""Đo trat-draft trên tám ca ở datasets/draft, gọi llama.cpp ở TRAT_LLM_URL.

cases.json là tám công văn công khai của Văn phòng Chính phủ (lấy từ datasets/summary): với mỗi văn bản tôi viết lại
"ý chính" như người soạn sẽ gõ, chọn độ dài và nơi nhận; văn bản tham khảo là công văn khác trong datasets/summary có
nhiều chữ chung với trích yếu và ý chính nhất. Script chỉ đo token, thời gian, số ô trống còn lại; bản nháp đúng sai thì
đọc bằng mắt trong tệp --out, so với văn bản thật.

    python -m scripts.bench_draft --out experiments/scores/draft_scores_v1.json
"""
import argparse
import json
import re
import time
from pathlib import Path

from server import llm
from trat import draft
from trat.provenance import snapshot

DATA = Path("datasets/draft")
POOL = Path("datasets/summary")


def words(text: str) -> set[str]:
    return {w for w in re.findall(r"\w+", text.lower()) if len(w) > 1}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--pool", type=Path, default=POOL)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    pool = [p for p in json.loads((args.pool / "pool.json").read_text(encoding="utf-8")) if p["type"] == "Công văn"]
    rows = []
    for case in json.loads((args.data / "cases.json").read_text(encoding="utf-8")):
        q = words(case["abstract"] + " " + case["purpose"])
        refs = sorted((p for p in pool if p["docid"] != case["case"]), key=lambda p: -len(q & words(p["summary"])))[:2]
        data = {"docType": case["docType"], "abstract": case["abstract"], "purpose": case["purpose"],
                "length": case["length"], "orgName": "Văn phòng Chính phủ", "recipients": case["recipients"],
                "references": [{"symbolNumber": p["number"], "abstract": p["summary"],
                                "text": (args.pool / "text" / f"{p['docid']}.txt").read_text(encoding="utf-8")[:4000]}
                               for p in refs]}
        started = time.time()
        text, usage = llm.content(draft.request(data))
        out = draft.finish(data, text)
        seconds = time.time() - started
        p, c = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        holes = re.findall(r"\[[^\]]*\]", out["body"])
        rows.append({"case": case["case"], "length": case["length"], "prompt_tokens": p, "completion_tokens": c,
                     "seconds": round(seconds, 1), "cluster_estimate_s": round(p / 180 + c / 10), "holes": holes,
                     "references": [r["number"] for r in refs], "out": out})
        print(f"{case['case']} {case['length']} đọc {p} viết {c} token, {seconds:.1f} giây, cụm ước "
              f"{p / 180 + c / 10:.0f} giây, ô trống {holes}", flush=True)
    report = {"cases": len(rows), "max_cluster_estimate_s": max(r["cluster_estimate_s"] for r in rows)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "rows": rows, "llm": llm.URL, "env": snapshot()},
                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
