"""Thêm trang không có vùng ký cho scripts.train_signzone (issue #29), để model học cả lúc trang không có gì để đặt.

    python -m scripts.sign_negatives datasets/docs datasets/signzone

Với mỗi văn bản train, val đã có nhãn trong <out>/labels.jsonl, lấy một trang giữa văn bản (không phải trang đầu, không
phải trang có nhãn, không phải hai trang cuối vì khối ký có thể lấn sang) có lớp text, vẽ không kèm form, ghi vào
<out>/img/ và <out>/negatives.jsonl với boxes rỗng. Văn bản test không lấy. Đã có negatives.jsonl thì dừng.
"""
import argparse
import json
import random
from pathlib import Path

from trat import pdf_text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--seed", type=int, default=29)
    args = parser.parse_args()
    target = args.out / "negatives.jsonl"
    if target.exists():
        raise SystemExit(f"{target} đã có, không ghi đè")
    rows = [json.loads(l) for l in (args.out / "labels.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    labeled: dict[str, set[int]] = {}
    split: dict[str, str] = {}
    for row in rows:
        labeled.setdefault(row["docid"], set()).add(row["page"])
        split[row["docid"]] = row["split"]
    rng = random.Random(args.seed)
    count = 0
    with open(target, "w", encoding="utf-8") as f:
        for docid in sorted(labeled):
            if split[docid] == "test":
                continue
            pdf = pdf_text.open_pdf(args.folder / "pdf" / f"{docid}.pdf")
            middle = [n for n in range(2, len(pdf) - 1) if n not in labeled[docid]]
            rng.shuffle(middle)
            for number in middle[:3]:
                page = pdf[number - 1]
                if len(page.get_textpage().get_text_range().strip()) < 200:
                    continue
                image = pdf_text.render(page)
                name = f"{docid}-p{number}.png"
                image.save(args.out / "img" / name, optimize=True)
                f.write(json.dumps({"image": f"img/{name}", "docid": docid, "page": number, "pages": len(pdf),
                                    "split": split[docid], "text": True, "size": list(image.size), "boxes": [],
                                    "lines": []}, ensure_ascii=False) + "\n")
                count += 1
                break
            pdf.close()
    print(f"{count} trang không có vùng ký")


if __name__ == "__main__":
    main()
