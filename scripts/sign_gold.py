"""Dựng golden dataset vùng ký (issue #29) từ nhãn máy dựng và kết quả soát bằng mắt.

    python -m scripts.sign_gold datasets/signzone experiments/signzone_gold_review.json

Lấy các trang test trong <data>/labels.jsonl, áp quyết định soát trong tệp review rồi ghi <data>/gold.jsonl. Tệp review
là danh sách {"page": "<docid>-p<số trang>", "drop": true} (bỏ cả trang) hay {"page", "skip": [loại khung]} (không
chấm các loại đó trên trang này, cộng với skip máy đã ghi), kèm "why" ghi lý do. Trang test không có trong tệp review là trang đã soát và nhãn
đúng. Đã có gold.jsonl thì dừng.

Có văn bản đóng dấu treo hay ký nháy lên vài chục trang phụ lục, nên một văn bản chỉ giữ tối đa EXTRA trang chỉ có con
dấu, ký nháy, dòng "Kèm theo" (trang có chữ ký, ô số, ô ngày giữ hết), để một văn bản không chiếm phần lớn điểm.
"""
import argparse
import json
from pathlib import Path

EXTRA = 2


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("data", type=Path)
    parser.add_argument("review", type=Path)
    args = parser.parse_args()
    target = args.data / "gold.jsonl"
    if target.exists():
        raise SystemExit(f"{target} đã có, không ghi đè")
    decisions = {d["page"]: d for d in json.loads(args.review.read_text(encoding="utf-8"))}
    rows = [json.loads(l) for l in (args.data / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    kept = dropped = capped = 0
    used = set()
    extra: dict[str, int] = {}
    with open(target, "w", encoding="utf-8") as f:
        for row in rows:
            if row["split"] != "test":
                continue
            key = f"{row['docid']}-p{row['page']}"
            decision = decisions.get(key, {})
            used.add(key)
            if decision.get("drop"):
                dropped += 1
                continue
            if not {b["label"] for b in row["boxes"]} & {"sign", "number", "date"}:
                extra[row["docid"]] = extra.get(row["docid"], 0) + 1
                if extra[row["docid"]] > EXTRA:
                    capped += 1
                    continue
            skip = sorted(set(row.get("skip", [])) | set(decision.get("skip", [])))
            if skip:
                row["skip"] = skip
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            kept += 1
    unknown = sorted(set(decisions) - used)
    if unknown:
        print("quyết định soát cho trang không có trong labels.jsonl:", ", ".join(unknown))
    print(f"gold {kept} trang, bỏ {dropped} trang theo soát, bớt {capped} trang phụ lục của cùng văn bản")


if __name__ == "__main__":
    main()
