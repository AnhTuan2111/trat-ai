"""Đo trat-summary trên văn bản gắn tay ở datasets/summary, gọi llama.cpp ở TRAT_LLM_URL.

pool.json là 60 công văn, thông báo, công điện công khai của Văn phòng Chính phủ, Thủ tướng; text/ là lớp chữ của tệp
PDF. Mỗi tệp trong gold/ và test/ là một văn bản tôi đọc rồi ghi các việc được giao: cơ quan, việc, thời hạn
(yyyy-MM-dd); thời hạn chỉ ghi tháng hay quý thì đánh dấu loose và không tính. gold/ là 17 văn bản đã dùng để chỉnh luật
và lời nhắc; test/ là 11 văn bản chưa dùng để chỉnh lời nhắc (bảy văn bản trong đó đã dùng để sửa ba luật tách việc).

Script chỉ đếm thời hạn: right là thời hạn trả về có trong nhãn, wrong là thời hạn trả về không có trong nhãn, missed là
thời hạn trong nhãn mà không trả về. Phần câu chữ (đúng cơ quan, đúng việc, không bịa) phải đọc bằng mắt trong tệp --out.
Thời gian ước cho cụm tính theo 180 token đọc và 10 token viết mỗi giây, là số ước, chưa đo trên cụm.

    python -m scripts.bench_summary --set test --out experiments/scores/summary_scores_v1.json
"""
import argparse
import json
import time
from pathlib import Path

from server import llm
from trat import summary
from trat.provenance import snapshot

DATA = Path("datasets/summary")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", type=Path, default=DATA)
    parser.add_argument("--set", choices=("gold", "test"), default="test")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    meta = {m["docid"]: m for m in json.loads((args.data / "pool.json").read_text(encoding="utf-8"))}
    right = wrong = missed = 0
    rows = []
    for path in sorted((args.data / args.set).glob("*.json")):
        gold = json.loads(path.read_text(encoding="utf-8"))
        m = meta[gold["docid"]]
        d, mo, y = m["date"].split("-")
        doc = {"docType": m["type"], "symbolNumber": m["number"], "documentDate": f"{y}-{mo}-{d}",
               "issuingOrg": m["issuer"], "abstract": m["summary"],
               "text": (args.data / "text" / f"{gold['docid']}.txt").read_text(encoding="utf-8")}
        started = time.time()
        body = summary.request(doc)
        text, usage = llm.content(body) if body else ("{}", {})
        out = summary.finish(doc, json.loads(text))
        seconds = time.time() - started
        want = {a["deadline"] for a in gold["actions"] if a.get("deadline") and not a.get("loose")}
        got = {a["deadline"] for a in out["actions"] if a["deadline"]}
        right += len(want & got)
        wrong += len(got - want)
        missed += len(want - got)
        p, c = usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0)
        rows.append({"docid": gold["docid"], "prompt_tokens": p, "completion_tokens": c, "seconds": round(seconds, 1),
                     "cluster_estimate_s": round(p / 180 + c / 10), "wrong": sorted(got - want),
                     "missed": sorted(want - got), "out": out})
        print(f"{gold['docid']} đọc {p} viết {c} token, {seconds:.1f} giây, cụm ước {p / 180 + c / 10:.0f} giây; "
              f"thời hạn sai {sorted(got - want)} sót {sorted(want - got)}", flush=True)
    report = {"set": args.set, "docs": len(rows), "deadlines": {"right": right, "wrong": wrong, "missed": missed},
              "max_cluster_estimate_s": max(r["cluster_estimate_s"] for r in rows)}
    print(json.dumps(report, ensure_ascii=False))
    if args.out:
        args.out.write_text(json.dumps({**report, "rows": rows, "llm": llm.URL, "env": snapshot()},
                                       ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
