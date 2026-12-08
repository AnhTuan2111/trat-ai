"""Cắt dòng tên người ký ở khối ký của các bản scan để train trat-ocr (issue #28).

    python -m scripts.signer_lines datasets/docs --split datasets/docs/split-v5.json --parts train,val \
        --extra C:/trat-data/add-A --extra C:/trat-data/add-B \
        --weights model/vietocr/numlines_2000lr1.pth --net model/signzone/zones.pt --out datasets/signerlines

Văn bản lấy từ các phần --parts của split (không bao giờ lấy tập test) và từ các thư mục --extra (mọi văn bản không có tên
trong split đều xếp vào train). Bản scan là văn bản mà trang đầu không có lớp text dùng được. Trong --max-pages trang đầu
(hệ thống chỉ OCR 20 trang), trang được model tìm vùng ký (trat.signnet) cho điểm khung chữ ký hay con dấu cao hơn thì
OCR trước, tối đa --max-ocr trang, tới khi thấy dòng tên. OCR một trang là vẽ ở 150 dpi kèm lớp form, bỏ mực màu
(trat.ink) để dấu đỏ không làm PP-OCR cắt mất chữ đầu của tên, tìm dòng rồi đọc bằng model --weights. Dòng chỉ gồm chữ
cái, cùng số từ với tên người ký trên cổng Chính phủ, dài 0,8-1,25 lần tên đó và giống tên từ --min-ratio (difflib trên
chữ bỏ dấu, bỏ khoảng trắng) thì giữ, label là tên trên cổng (in hoa khi dòng in hoa). Văn bản liên tịch có nhiều người
ký thì xét từng tên. Dòng giữ lại cắt ở mọi mức --dpis, mỗi mức hai bản: ảnh gốc còn dấu đỏ và ảnh đã bỏ mực (bản scan
xám thì hai bản như nhau nên chỉ lưu một).

--for-test --parts test dựng bộ chấm dòng tên trên tập test; label đã lọc theo chữ model --weights đọc ra, nên bộ này
thiên về dòng model đó đọc gần đúng, chỉ để so hai model, còn điểm thật là điểm trọn chuỗi OCR rồi trat-extract.

Một người ký hàng trăm văn bản, nên mỗi tên chỉ lấy tối đa --per-name văn bản mỗi phần để model không học thuộc vài tên.
Ghi ảnh vào <out>/img, danh sách "đường dẫn<TAB>label" theo dạng của VietOCR vào <out>/<phần>.txt và chi tiết từng dòng
(chữ đọc được, độ giống) vào <out>/<phần>.jsonl; thư mục --out đã có thì dừng, không ghi đè.
"""
import argparse
import difflib
import json
import random
import re
import time
import unicodedata
from collections import Counter
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium
import torch

from server.engine import Engine
from trat import pdf_text
from trat.docmodel import fold
from trat.ink import drop_ink
from trat.recognizer import load_recognizer
from trat.signlayout import ZoneModels, host_jpeg
from trat.signnet import predict


def squash(text: str) -> str:
    return re.sub(r"\s+", "", fold(text))


def names(signer: str) -> list[str]:
    out = []
    for name in signer.split(","):
        name = " ".join(unicodedata.normalize("NFC", name).replace("\u00d0", "\u0110").split())
        if len(name.split()) >= 2:
            out.append(name)
    return out


def plain_name(text: str, name: str) -> bool:
    """Dòng chỉ có chữ cái, cùng số từ với tên và dài 0,8-1,25 lần tên. Dòng "- Nguyễn Văn A" (Nơi nhận) hay "2. Nguyễn
    Văn A" có thêm tiền tố mà label không có; dòng ít từ hơn là dòng bị dấu đỏ cắt mất chữ đầu ("Đức Phớc")."""
    return (bool(re.fullmatch(r"[^\W\d_]+( [^\W\d_]+)*", text.strip())) and len(text.split()) == len(name.split())
            and 0.8 <= len(squash(text)) / len(squash(name)) <= 1.25)


def read_docs(folder: Path) -> dict:
    meta = {}
    for line in (folder / "meta.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            meta[row["docid"]] = row
    return meta


def page_order(pdf, net, device: str, max_pages: int) -> list[int]:
    """Thứ tự trang nên OCR: model tìm vùng ký học trên trang chưa ký nên trên bản scan đã ký nó chỉ cho điểm thấp, nhưng
    trang có khung chữ ký hay con dấu điểm cao hơn vẫn hay là trang ký. Trang có điểm từ 0,1 xếp trước theo điểm, rồi tới
    các trang còn lại theo thứ tự trong văn bản."""
    scores = []
    for index in range(min(len(pdf), max_pages)):
        image = host_jpeg(pdf[index].render(scale=100 / 72, may_draw_forms=True).to_pil(), dpi=100)
        with torch.no_grad():
            found = [b["score"] for b in predict(net, image, device=device, threshold=0.1) if b["label"] in ("sign", "seal")]
        scores.append(max(found, default=0.0))
    first = sorted((i for i, v in enumerate(scores) if v >= 0.1), key=lambda i: -scores[i])
    return first + [i for i in range(len(scores)) if i not in first]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--parts", default="train,val")
    parser.add_argument("--extra", type=Path, action="append", default=[], help="thư mục văn bản tải thêm, xếp vào train")
    parser.add_argument("--weights", required=True)
    parser.add_argument("--net", type=Path, required=True)
    parser.add_argument("--dpis", default="150,200")
    parser.add_argument("--min-ratio", type=float, default=0.7)
    parser.add_argument("--per-name", type=int, default=20)
    parser.add_argument("--max-pages", type=int, default=20)
    parser.add_argument("--max-ocr", type=int, default=6, help="số trang OCR tối đa mỗi văn bản khi tìm dòng tên")
    parser.add_argument("--limit", type=int, default=0, help="chỉ xét chừng này văn bản mỗi phần, để chạy thử")
    parser.add_argument("--max-docs", type=int, default=0, help="đủ chừng này văn bản có dòng tên trong một phần thì dừng phần đó")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--for-test", action="store_true", help="cho lấy phần test, chỉ để dựng bộ chấm, không để train")
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"{args.out} đã có, không ghi đè")
    split = json.loads(args.split.read_text(encoding="utf-8"))
    parts = args.parts.split(",")
    if "test" in parts and not args.for_test:
        raise SystemExit("không lấy tập test để train")
    if args.for_test and (parts != ["test"] or args.extra):
        raise SystemExit("--for-test chỉ đi với --parts test, không kèm --extra")
    listed = {d for part in split.values() if isinstance(part, list) for d in part}

    meta, jobs = {}, {part: [] for part in parts}
    for docid, row in read_docs(args.folder).items():
        meta[docid] = (row, args.folder)
    for part in parts:
        jobs[part] = [d for d in split[part] if d in meta]
    for folder in args.extra:
        for docid, row in read_docs(folder).items():
            if docid not in listed and docid not in meta and (folder / "pdf" / f"{docid}.pdf").exists():
                meta[docid] = (row, folder)
                jobs.setdefault("train", []).append(docid)
    if "train" not in parts:
        jobs.pop("train", None)

    device = "cuda:0" if torch.cuda.is_available() else "cpu"
    net = ZoneModels().net(args.net).to(device)
    reader = load_recognizer("vgg_seq2seq", args.weights, device=device)
    engine = Engine()
    dpis = [int(d) for d in args.dpis.split(",")]
    (args.out / "img").mkdir(parents=True)
    for part, docids in jobs.items():
        random.Random(28).shuffle(docids)
        if args.limit:
            docids = docids[:args.limit]
        taken, rows, details, skipped = Counter(), [], [], Counter()
        started = time.time()
        for number, docid in enumerate(docids, 1):
            if args.max_docs and sum(taken.values()) >= args.max_docs:
                break
            row, folder = meta[docid]
            wanted = [n for n in names(row.get("signer") or "") if taken[n] < args.per_name]
            if not wanted:
                skipped["đủ tên"] += 1
                continue
            path = folder / "pdf" / f"{docid}.pdf"
            if not path.exists():
                continue
            check = pdf_text.open_pdf(path)
            scanned = not pdf_text.has_good_text(check[0])
            check.close()
            if not scanned:
                skipped["có lớp text"] += 1
                continue
            pdf = pdfium.PdfDocument(path)
            pdf.init_forms()
            got = {}  # tên -> (trang, khung dòng ở 150 dpi, chữ đọc được, độ giống, in hoa)
            for index in page_order(pdf, net, device, args.max_pages)[:args.max_ocr]:
                page = drop_ink(pdf[index].render(scale=150 / 72, may_draw_forms=True).to_pil().convert("RGB"))
                polys = engine.detector().predict(np.array(page)[:, :, ::-1].copy())[0]["dt_polys"]
                lines = [(float(p[:, 0].min()), float(p[:, 1].min()), float(p[:, 0].max()), float(p[:, 1].max()))
                         for p in polys]
                texts = reader.predict_batch([page.crop(line) for line in lines]) if lines else []
                for name in wanted:
                    target = squash(name)
                    scored = [(difflib.SequenceMatcher(None, squash(t), target).ratio(), i) for i, t in enumerate(texts)
                              if plain_name(t, name)]
                    if not scored or name in got:
                        continue
                    ratio, i = max(scored)
                    if ratio >= args.min_ratio:
                        letters = [c for c in texts[i] if c.isalpha()]
                        upper = bool(letters) and sum(c.isupper() for c in letters) > 0.8 * len(letters)
                        got[name] = (index, lines[i], texts[i], ratio, upper)
                if len(got) == len(wanted):
                    break
            if not got:
                skipped["không thấy dòng tên"] += 1
            for name, (index, line, text, ratio, upper) in got.items():
                label = name.upper() if upper else name
                k = names(row["signer"]).index(name)
                for dpi in dpis:
                    page = pdf[index].render(scale=dpi / 72, may_draw_forms=True).to_pil().convert("RGB")
                    box = [v * dpi / 150 for v in line]
                    raw = page.crop(box)
                    clean = drop_ink(raw)
                    # bản scan xám không có mực màu, bỏ mực ra ảnh y hệt: lưu một bản để mẫu đó không bị nhân đôi
                    same = np.array_equal(np.asarray(clean), np.asarray(raw))
                    for kind, image in (("raw", raw),) if same else (("ink", clean), ("raw", raw)):
                        file = f"img/{docid}_{k}_{dpi}_{kind}.png"
                        image.save(args.out / file)
                        rows.append(f"{file}	{label}")
                        details.append({"image": file, "label": label, "read": text, "ratio": round(ratio, 3),
                                        "docid": docid, "page": index + 1, "dpi": dpi})
            pdf.close()
            for name in got:
                taken[name] += 1
            if number % 50 == 0:
                print(f"{part} {number}/{len(docids)}: {len(rows)} dòng, {len(taken)} tên, "
                      f"{(time.time() - started) / number:.1f} giây mỗi văn bản, bỏ {dict(skipped)}", flush=True)
        (args.out / f"{part}.txt").write_text("\n".join(rows) + "\n", encoding="utf-8")
        (args.out / f"{part}.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in details),
                                                encoding="utf-8")
        print(f"{part}: {len(rows)} dòng từ {sum(taken.values())} văn bản, {len(taken)} tên, bỏ {dict(skipped)}", flush=True)


if __name__ == "__main__":
    main()
