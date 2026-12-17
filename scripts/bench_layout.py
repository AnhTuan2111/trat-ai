"""Chấm trat-sign-layout trên tập test của datasets/docs (issue #21).

    python -m scripts.bench_layout datasets/docs --split datasets/docs/split-v5.json --out experiments/scores/layout_bench.json

Mỗi văn bản có lớp text: dựng các dòng của trang đầu và trang ký (docmodel.signing_page) như trang Chạy thử dựng cho
model (server.playground.layout_page), danh sách người ký là tên người ký trên cổng, rồi gọi server.provider.sign_layout.
Đáp án lấy từ meta.jsonl của cổng Chính phủ, không lấy từ luật của model:
- dòng số: dòng ở trang đầu có chữ "số" và phần ký hiệu sau dấu "/" đầu tiên của số trên cổng ("/2026/QH16");
- dòng ngày: dòng ở trang đầu dạng "<địa danh>, ngày ... tháng ... năm <năm trên cổng>" (văn bản ký số để trống số);
- dòng họ tên: dòng ở trang ký chỉ có họ tên người ký trên cổng (không có thì dòng cuối có họ tên đó); kèm kiểm
  signerIndex trỏ đúng người ký đó.
Chỉ xét dòng số, dòng ngày ở 40% phía trên trang đầu; bỏ văn bản hợp nhất. Văn bản không dò ra đáp án của trường nào
thì không tính trường đó. Đây là văn bản đã ban hành, không phải bản dự thảo
mà hệ thống gửi lúc trình ký, nhưng bố cục số, ngày, khối ký theo cùng Nghị định 30/2020/NĐ-CP.
"""
import argparse
import json
import re
from pathlib import Path

from server import provider
from server.playground import layout_page
from trat import pdf_text
from trat.docmodel import fold, signing_page
from trat.textlines import to_lines
from trat.provenance import snapshot

FIELDS = {"number": "Dòng số", "date": "Dòng ngày", "name": "Dòng họ tên người ký", "signer": "Trỏ đúng người ký"}


def squash(text: str) -> str:
    return re.sub(r"\s+", "", fold(text))


def top(page: dict) -> list[dict]:
    """Các dòng ở 40% phía trên trang (toạ độ dòng tính theo phần trăm trang)."""
    return [l for l in page["lines"] if l["box"][1] < 40]


def gold(meta: dict, first: dict, sign: dict) -> dict:
    out = {}
    number = meta.get("number", "")
    if "/" in number:
        key = squash(number[number.index("/"):])
        out["number"] = next((l["id"] for l in top(first) if key in squash(l["text"]) and "so" in fold(l["text"])), None)
    year = (meta.get("date") or "")[-4:]
    if year.isdigit():
        # dòng ngày ban hành ở phần đầu trang, không phải câu dẫn chiếu "Thông tư số ... ngày ... năm ..." trong thân bài
        # dòng "<địa danh>, ngày ... tháng ... năm <năm>" ở phần đầu trang; văn bản ký số để trống cả năm
        out["date"] = next((l["id"] for l in top(first)
                            if re.search(rf",\s*ngay(?![a-z]).*thang.*nam\s*({year})?\s*$", fold(" ".join(l["text"].split())))), None)
    signer = " ".join((meta.get("signer") or "").split())
    if len(signer) > 4:
        lines = [l for l in sign["lines"] if re.search(rf"(?<![a-z]){re.escape(fold(signer))}(?![a-z])", fold(" ".join(l["text"].split())))]
        # họ tên còn có thể nằm trong danh sách nơi nhận ("- VPCP: BTCN, PCN Phạm Mạnh Cường"): ưu tiên dòng chỉ có họ tên
        alone = [l for l in lines if squash(l["text"].split("|")[-1]) == squash(signer)]
        pick = (alone or lines)[-1] if lines else None
        out["name"] = pick["id"] if pick else None
        out["signer"] = out["name"]
    return {k: v for k, v in out.items() if v}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    test = json.loads(args.split.read_text(encoding="utf-8"))["test"]
    hits = {f: 0 for f in FIELDS}
    totals = {f: 0 for f in FIELDS}
    wrong = []
    docs = 0
    for docid in test:
        path = args.folder / "pdf" / f"{docid}.pdf"
        # văn bản hợp nhất không có phần đầu và khối ký theo thể thức thường
        if docid not in meta or not path.exists() or meta[docid].get("type") == "Văn bản hợp nhất":
            continue
        pdf = pdf_text.open_pdf(path)
        if not pdf_text.has_good_text(pdf[0]):
            continue
        texts = [to_lines(pdf_text.pieces(pdf[i])) for i in range(len(pdf))]
        sign_index = signing_page(texts) if len(pdf) > 1 else 0
        pages = []
        for n in sorted({0, sign_index}):
            width, height = pdf[n].get_size()
            page, _ = layout_page(n + 1, pdf_text.pieces(pdf[n]), width * pdf_text.DPI / 72, height * pdf_text.DPI / 72)
            pages.append(page)
        first, sign = pages[0], pages[-1]
        answer = gold(meta[docid], first, sign)
        if not answer:
            continue
        docs += 1
        data = {"fileRole": "MAIN", "pageCount": len(pdf), "signers": [meta[docid]["signer"]], "pages": pages}
        out = provider.sign_layout(data, [])
        blocks = out.get("signBlocks") or []
        got = {"number": out.get("numberLine"), "date": out.get("dateLine"),
               "name": next((b["nameLine"] for b in blocks if b.get("nameLine") == answer.get("name")), blocks[-1]["nameLine"] if blocks else None),
               "signer": next((b["nameLine"] for b in blocks if b.get("signerIndex") == 0), None)}
        for field, line_id in answer.items():
            totals[field] += 1
            if got[field] == line_id:
                hits[field] += 1
            else:
                text = {l["id"]: l["text"] for p in pages for l in p["lines"]}
                wrong.append({"doc": docid, "field": field, "want": text.get(line_id), "got": text.get(got[field] or "")})
        pdf.close()
    report = {"docs": docs, "scores": {f: [hits[f], totals[f]] for f in FIELDS}, "wrong": wrong[:60]}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    for field, name in FIELDS.items():
        print(f"{name}: {hits[field]}/{totals[field]}")


if __name__ == "__main__":
    main()
