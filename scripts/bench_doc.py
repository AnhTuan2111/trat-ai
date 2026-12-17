"""Benchmark trat-extract và trat-classify trên tập test của datasets/docs, theo từng loại chữ đầu vào (issue #6).

    python -m scripts.bench_doc datasets/docs --models v1=model/doc/type-v1,model/doc/fields-v1 v4=model/doc/type,model/doc/fields \
        --text before=datasets/docs/text-noforms after=datasets/docs/text --out experiments/scores/doc_bench.json

Mỗi văn bản test được chấm trên ba loại chữ:
- "qlvb": chỉ lớp text của PDF, không OCR gì thêm, các trang nối liền rồi tách bằng server.provider.split_text như máy
  chủ. Hệ thống quản lý văn bản đọc lớp text như vậy rồi gửi sang Trát,
  nên văn bản ký số tới tay model với số và ngày để trống (hệ thống ký số ghi hai thứ đó vào ô chữ ký, không vào lớp
  text). Chỉ có ở PDF có lớp text.
- "<nhãn>.text": tệp <docid>.json trong thư mục chữ đó: lớp text, cộng OCR phần đầu trang khi lớp text để trống số, ngày.
- "<nhãn>.ocr": tệp <docid>.ocr.json: OCR cả trang đầu và trang ký (bản scan không có lớp text thì là trang cuối).
Chỉ chấm những văn bản có đủ tệp ở mọi thư mục chữ, để các cột so trên cùng một tập văn bản.

Mỗi model ghi "<nhãn>=<thư mục phân loại>,<thư mục trích thông tin>". Một trường tính là đúng khi giá trị model trả ra
khớp đáp án trên cổng sau khi bỏ dấu, viết thường, bỏ ký tự không phải chữ số; ngày so theo dd-MM-yyyy. Cột "rule" là mốc
so sánh bằng luật (cụm sau "Số:", cụm "ngày ... tháng ... năm ..." đầu tiên).
"""
import argparse
import json
import re
from pathlib import Path

import torch
from transformers import AutoModelForSequenceClassification, AutoModelForTokenClassification, AutoTokenizer

from scripts.train_doc import BASE, extract, predict_logits, rule_fields, same
from server.provider import split_text
from trat import docmodel, pdf_text
from trat.docmodel import FIELDS, fold, to_date
from trat.heading import org_names, signer_title
from trat.textlines import to_lines
from trat.provenance import snapshot


def qlvb_text(pdf_path: Path) -> dict | None:
    pdf = pdf_text.open_pdf(pdf_path)
    if not pdf_text.has_good_text(pdf[0]):
        return None
    pages = [to_lines(pdf_text.pieces(pdf[i])) for i in range(len(pdf))]
    first, last = split_text("\n".join(pages))  # tách như máy chủ
    return {"first": first, "last": last}


def correct(field: str, got: str, meta: dict) -> bool:
    truth = meta.get(field, "")
    return bool(truth) and (to_date(got) == truth if field == "date" else same(got, truth))


def same_org(got: str | None, truth: str) -> bool:
    """Cổng ghi cơ quan ban hành dạng rút gọn ("UBND Tỉnh Ninh Bình"), văn bản ghi đủ và in hoa."""
    def norm(value: str) -> str:
        value = fold(value)
        for short, full in (("ubnd", "uy ban nhan dan"), ("hdnd", "hoi dong nhan dan"), ("tp", "thanh pho")):
            value = re.sub(rf"(?<![a-z]){short}(?![a-z])\.?", full, value)
        return re.sub(r"[^a-z0-9]", "", value)
    return bool(got) and bool(truth) and norm(got) == norm(truth)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--models", nargs="+", required=True)
    parser.add_argument("--text", nargs="+", required=True, help="<nhãn>=<thư mục chữ>")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--split", type=Path, help="tệp chia tập lấy danh sách test, mặc định <thư mục>/split.json; dùng bản "
                                                   "lưu cũ để so với các lượt trước khi train đã thêm văn bản mới vào test")
    parser.add_argument("--examples", action="store_true", help="ghi thêm đáp án và giá trị model trả cho từng văn bản")
    args = parser.parse_args()
    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    meta = {}
    for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        meta[row["docid"]] = row
    test = json.loads((args.split or args.folder / "split.json").read_text(encoding="utf-8"))["test"]
    dirs = dict(t.split("=", 1) for t in args.text)

    inputs = {}  # tên loại chữ -> {docid: {"first", "last"}}
    for suffix, kind in ((".json", "text"), (".ocr.json", "ocr")):
        common = [d for d in test if d in meta and all((Path(p) / f"{d}{suffix}").exists() for p in dirs.values())]
        for label, path in dirs.items():
            inputs[f"{label}.{kind}"] = {d: json.loads((Path(path) / f"{d}{suffix}").read_text(encoding="utf-8")) for d in common}
        if kind == "text":
            inputs["qlvb"] = {d: t for d in common if (t := qlvb_text(args.folder / "pdf" / f"{d}.pdf"))}

    tokenizer = AutoTokenizer.from_pretrained(BASE)
    items = {}
    for name, docs in inputs.items():
        items[name] = []
        for docid, doc in docs.items():
            text, ids, offsets = docmodel.encode(tokenizer, doc["first"], doc["last"])
            items[name].append({"ids": ids, "offsets": offsets, "text": text, "docid": docid, "label": 0})

    report = {"inputs": {name: len(docs) for name, docs in inputs.items()}, "scores": {}, "examples": {}}
    for name, docs in items.items():
        rule = {f: sum(correct(f, rule_fields(c["text"]).get(f, ""), meta[c["docid"]]) for c in docs) for f in ("number", "date")}
        report["scores"].setdefault("rule", {})[name] = {f: [n, len(docs)] for f, n in rule.items()}
    for pair in args.models:
        label, dirs_pair = pair.split("=", 1)
        type_dir, fields_dir = dirs_pair.split(",")
        classes = json.loads((Path(type_dir) / "report.json").read_text(encoding="utf-8"))["classes"]
        scores = report["scores"].setdefault(label, {})
        outputs = {}
        model = AutoModelForTokenClassification.from_pretrained(fields_dir).to(device)
        for name, docs in items.items():
            got = [(c, extract(c, logits)) for c, logits in predict_logits(model, docs, device)]
            outputs[name] = {c["docid"]: values for c, values in got}
            scores[name] = {f: [sum(correct(f, values.get(f, ""), meta[c["docid"]]) for c, values in got), len(got)] for f in FIELDS}
            # cơ quan ban hành, chức vụ người ký đọc bằng luật (#13); văn bản hợp nhất không có tên cơ quan ở phần đầu
            own = [c for c, _ in got if meta[c["docid"]]["type"] != "Văn bản hợp nhất"]
            docs_in = inputs[name]
            scores[name]["issuer"] = [sum(same_org(org_names(docs_in[c["docid"]]["first"])[0], meta[c["docid"]]["issuer"])
                                          for c in own), len(own)]
            titles = [signer_title(docs_in[c["docid"]]["last"] or docs_in[c["docid"]]["first"], v.get("signer", ""))
                      for c, v in got if v.get("signer")]
            scores[name]["title_found"] = [sum(1 for t in titles if t), len(got)]
        del model
        model = AutoModelForSequenceClassification.from_pretrained(type_dir).to(device)
        for name, docs in items.items():
            hit = 0
            for c, logits in predict_logits(model, docs, device):
                truth = meta[c["docid"]]["type"]
                hit += classes[int(logits.argmax())] == (truth if truth in classes else "Khác")
            scores[name]["type"] = [hit, len(docs)]
        del model
        torch.cuda.empty_cache()
        report["examples"][label] = outputs
    if args.examples:
        report["truth"] = {d: {f: meta[d].get(f, "") for f in FIELDS} for d in inputs["qlvb"]}
    else:
        del report["examples"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    for label, rows in report["scores"].items():
        for name, row in rows.items():
            print(label, name, {f: f"{a}/{b}" for f, (a, b) in row.items()})


if __name__ == "__main__":
    main()
