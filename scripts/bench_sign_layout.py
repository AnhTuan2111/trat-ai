"""Chấm trat-sign-layout trên golden dataset của scripts.sign_layout_gold (issue #47).

    python -m scripts.bench_sign_layout datasets/signlayout --zones <model .pt> --initial <bộ chấm .pkl> --out <ra.json>

Mỗi mục chạy như trang Chạy thử chạy: vẽ các trang gửi đi như server/main.py page_image(forms=False) (ảnh tải lên thì
giữ nguyên ảnh), dòng chữ của lớp text như server.playground.layout_page, ảnh JPEG 100 dpi, rồi gọi
server.provider.sign_layout với model chỉ định. Khung đáp án trúng khi tâm một khung đoán cùng loại nằm trong nó, nới
thêm 5 mm (chữ ký, con dấu) hay 3 mm (các loại khác) theo cỡ thật của trang. Khung đoán không trúng đáp án nào là báo
nhầm. Ký nháy chỉ chấm ở mục có đáp án ký nháy, vì hệ thống chỉ đặt ký nháy khi văn bản đang chờ ký nháy; loại nằm
trong "skip" của trang thì không chấm. Một văn bản đặt đúng chữ ký khi mọi khung chữ ký đáp án đều trúng và không khung
chữ ký nào báo nhầm.
"""
import argparse
import json
import time
from collections import defaultdict
from pathlib import Path

from PIL import Image

from server import provider
from server.playground import layout_page
from trat import pdf_text
from trat.signlayout import host_jpeg
from trat.provenance import snapshot

KINDS = {"SIGN": "sign", "STAMP": "seal", "NUMBER": "number", "DATE": "date", "INITIAL": "initial", "ATTACH_REF": "ref"}
LABELS = ("sign", "seal", "number", "date", "initial", "ref")
MARGIN_MM = {"sign": 5.0, "seal": 5.0}
GROUP_NAMES = {"pdf-text": "PDF có lớp text", "pdf-form": "PDF mẫu biểu", "pdf-scan": "PDF scan đã ký",
               "image-signed": "Ảnh văn bản đã ký", "image-form": "Ảnh mẫu biểu", "photo": "Ảnh chụp", "tried": "Tệp đã thử"}


def run_item(root: Path, x: dict) -> tuple[dict, dict]:
    """Kết quả của provider cho một mục, cùng các trang đã gửi (để đổi id dòng ra chữ)."""
    path = root / x["file"]
    pages, images = [], []
    if x["kind"] == "pdf":
        pdf = pdf_text.open_pdf(path)
        is_text = pdf_text.has_good_text(pdf[0])
        for n in x["sent"]:
            full = pdf_text.render(pdf[n])
            if is_text:
                layout, _ = layout_page(n + 1, pdf_text.pieces(pdf[n]), *full.size)
            else:
                layout = {"page": n + 1, "hasText": False, "lines": []}
            pages.append(layout)
            images.append(host_jpeg(full))
        pdf.close()
    else:
        pages.append({"page": 1, "hasText": False, "lines": []})
        images.append(host_jpeg(Image.open(path).convert("RGB")))
    data = {"fileRole": "MAIN", "pageCount": x["pages"], "signers": [s for s in x.get("signers") or [] if s], "pages": pages}
    return provider.sign_layout(data, images), {"pages": pages}


def inside(point, box, margin) -> bool:
    return box[0] - margin[0] <= point[0] <= box[2] + margin[0] and box[1] - margin[1] <= point[1] <= box[3] + margin[1]


def score_item(x: dict, output: dict) -> dict:
    """Trúng, trượt, báo nhầm của từng loại khung trên một mục, kèm chi tiết để vẽ tờ soát."""
    stats = {label: [0, 0, 0] for label in LABELS}
    has_initial = any(b["label"] == "initial" for v in x["answers"].values() for b in v)
    detail = []
    for n in x["sent"]:
        page = str(n + 1)
        mm = x["mm"][page]
        skip = set(x["skip"].get(page, []))
        if not has_initial:
            skip.add("initial")
        want = [b for b in x["answers"].get(page, []) if b["label"] not in skip]
        got = [{"label": KINDS.get(z["kind"], z["kind"]), "box": z["box"], "score": z.get("confidence")}
               for z in output.get("zones") or [] if z["page"] == n + 1]
        got = [g for g in got if g["label"] not in skip]
        for label in LABELS:
            margin_mm = MARGIN_MM.get(label, 3.0)
            margin = (margin_mm * 100 / mm[0], margin_mm * 100 / mm[1])
            ws = [w for w in want if w["label"] == label]
            gs = [g for g in got if g["label"] == label]
            centers = [((g["box"][0] + g["box"][2]) / 2, (g["box"][1] + g["box"][3]) / 2) for g in gs]
            for w in ws:
                hit = any(inside(c, w["box"], margin) for c in centers)
                stats[label][0] += hit
                stats[label][1] += 1
                detail.append({"page": n + 1, "label": label, "box": w["box"], "kind": "hit" if hit else "miss"})
            for g, c in zip(gs, centers):
                if not any(inside(c, w["box"], margin) for w in ws):
                    stats[label][2] += 1
                    detail.append({"page": n + 1, "label": label, "box": g["box"], "kind": "false", "score": g["score"]})
                else:
                    detail.append({"page": n + 1, "label": label, "box": g["box"], "kind": "pred", "score": g["score"]})
    sign_ok = stats["sign"][1] > 0 and stats["sign"][0] == stats["sign"][1] and stats["sign"][2] == 0
    return {"stats": stats, "sign_ok": sign_ok, "detail": detail}


def score_lines(x: dict, output: dict) -> dict:
    """Dòng số, dòng ngày, dòng họ tên của mục có lớp text: True, False theo từng trường có đáp án."""
    want = x.get("lines") or {}
    blocks = output.get("signBlocks") or []
    got = {"number": output.get("numberLine"), "date": output.get("dateLine")}
    out = {}
    for field in ("number", "date"):
        if want.get(field):
            out[field] = got[field] == want[field]
    if want.get("name"):
        block = next((b for b in blocks if b.get("nameLine") == want["name"]), None)
        out["name"] = block is not None
        if x.get("signers"):
            out["signer"] = block is not None and block.get("signerIndex") == 0
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("gold", type=Path, help="thư mục golden dataset, có gold.jsonl và files/")
    parser.add_argument("--zones", type=Path, required=True)
    parser.add_argument("--initial", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--scores", type=Path, help="ghi thêm điểm theo khuôn scores của bản phát hành (server.releases)")
    args = parser.parse_args()
    provider.zones_path = lambda: args.zones
    provider.initial_path = lambda: args.initial
    # fill_info đọc chữ bằng OCR trên bản scan, ảnh nên cần engine như lúc chạy server
    from server.engine import Engine
    provider.engine = Engine()
    rows = [json.loads(l) for l in (args.gold / "gold.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    groups = defaultdict(lambda: {"docs": 0, "sign_ok": 0, "stats": {label: [0, 0, 0] for label in LABELS}})
    lines = defaultdict(lambda: [0, 0])
    items, seconds = [], []
    for x in rows:
        started = time.time()
        output, sent = run_item(args.gold, x)
        seconds.append(time.time() - started)
        scored = score_item(x, output)
        checked = score_lines(x, output)
        for key in (x["group"], "all"):
            g = groups[key]
            g["docs"] += 1
            g["sign_ok"] += scored["sign_ok"]
            for label, s in scored["stats"].items():
                g["stats"][label] = [a + b for a, b in zip(g["stats"][label], s)]
        for field, ok in checked.items():
            lines[field][0] += ok
            lines[field][1] += 1
        text = {l["id"]: l["text"] for p in sent["pages"] for l in p["lines"]}
        items.append({"id": x["id"], "group": x["group"], "sign_ok": scored["sign_ok"], "stats": scored["stats"],
                      "detail": scored["detail"], "lines": checked,
                      "got_lines": {"number": text.get(output.get("numberLine") or ""),
                                    "date": text.get(output.get("dateLine") or ""),
                                    "names": [text.get(b.get("nameLine") or "") for b in output.get("signBlocks") or []]}})
    seconds.sort()
    report = {"gold": str(args.gold), "zones": str(args.zones), "initial": str(args.initial), "items": len(rows),
              "median_seconds": round(seconds[len(seconds) // 2], 2) if seconds else None,
              "groups": dict(groups), "lines": dict(lines), "per_item": items}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, g in groups.items():
        cells = ", ".join(f"{label} {s[0]}/{s[1]} nhầm {s[2]}" for label, s in g["stats"].items() if s[1] or s[2])
        print(f"{GROUP_NAMES.get(key, 'Cả bộ')}: đặt đúng chữ ký {g['sign_ok']}/{g['docs']} văn bản; {cells}")
    print("dòng:", {k: f"{v[0]}/{v[1]}" for k, v in lines.items()})
    if args.scores:
        args.scores.write_text(json.dumps(release_scores(dict(groups), dict(lines)), ensure_ascii=False, indent=1),
                               encoding="utf-8")


LABEL_NAMES = {"sign": "Chữ ký", "seal": "Con dấu", "number": "Ô số", "date": "Ô ngày", "initial": "Ký nháy"}
LINE_NAMES = {"number": "Dòng số", "date": "Dòng ngày", "name": "Dòng họ tên người ký", "signer": "Trỏ đúng người ký"}


def release_scores(groups: dict, lines: dict) -> list[dict]:
    """Điểm cho trang phát hành: tỉ lệ văn bản đặt đúng chữ ký theo cả bộ và từng loại tệp, từng loại khung trên cả bộ,
    các dòng chữ; detail ghi số đếm và số khung báo nhầm."""
    out = []

    def add(name, hit, total, detail):
        if total:
            out.append({"name": name, "value": round(hit / total, 5), "detail": detail})

    for key in ("all", *GROUP_NAMES):
        if key in groups:
            g = groups[key]
            group = GROUP_NAMES.get(key, "")
            # "Ảnh chụp" thành "ảnh chụp", "PDF scan" giữ nguyên
            group = group[0].lower() + group[1:] if group[1:2].islower() else group
            name = "Đặt đúng chữ ký" + (f", {group}" if group else "")
            add(name, g["sign_ok"], g["docs"], f"{g['sign_ok']}/{g['docs']} tệp")
    for label, name in LABEL_NAMES.items():
        s = groups["all"]["stats"][label]
        add(name, s[0], s[1], f"{s[0]}/{s[1]} khung, báo nhầm {s[2]}")
    for field, name in LINE_NAMES.items():
        if field in lines:
            add(name, lines[field][0], lines[field][1], f"{lines[field][0]}/{lines[field][1]} văn bản có lớp text")
    return out


if __name__ == "__main__":
    main()
