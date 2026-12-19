"""Đo trat-ocr trên cả trang: ảnh xấu thật (chụp nghiêng, mờ, thiếu sáng, scan bẩn), chữ đúng do người đọc gõ lại.

Khác bench_ocr của golden cũ (đọc từng ảnh dòng đã cắt sẵn), ở đây ảnh trang đi qua cả đường chạy thật của máy chủ:
tiền xử lý, tìm dòng, đọc dòng. Mỗi dòng đáp án được so với dòng đọc ra giống nó nhất, cho phép dòng đáp án nằm trong
một dòng đọc ra dài hơn (model gộp hai cột thành một dòng), nên thứ tự dòng không ảnh hưởng điểm.

    python -m scripts.bench_ocr_pages <thư mục golden> --out <tệp kết quả> [--no-prepare] [--angles 0,12,73]

Thư mục golden có pages/<id>.<đuôi> và labels.jsonl, mỗi dòng {"id", "lines": [...], "unsure": [...]}; "unsure" là
số thứ tự (từ 0) của những dòng người đọc không chắc, các dòng ấy không tính điểm nhưng vẫn không bị coi là rác.
--angles quay ảnh thật đi từng góc (ngược chiều kim đồng hồ) trước khi đưa vào, để đo riêng khả năng chịu góc nghiêng;
phần này là ảnh dựng từ ảnh thật, không phải ảnh chụp ở góc đó.

Số in ra: dòng đúng trọn, tỉ lệ ký tự sai trên tổng ký tự đáp án (CER), số dòng đọc ra không khớp dòng đáp án nào
(rác: đọc chữ từ vết bẩn, hình vẽ).
"""
import argparse
import json
import sys
import time
import unicodedata
from pathlib import Path

import numpy as np
from PIL import Image
from rapidfuzz import fuzz

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def norm(text: str) -> str:
    return " ".join(unicodedata.normalize("NFC", text).split())


def infix_distance(needle: str, hay: str) -> int:
    """Số phép sửa ít nhất để needle khớp một đoạn liền của hay (đầu và cuối hay được bỏ không tốn gì)."""
    if not needle:
        return 0
    hay_arr = np.frombuffer(hay.encode("utf-32-le"), dtype=np.uint32)
    prev = np.zeros(len(hay) + 1, dtype=np.int32)
    for i, ch in enumerate(needle, 1):
        code = ord(ch)
        sub = prev[:-1] + (hay_arr != code)
        cur = np.empty_like(prev)
        cur[0] = i
        cur[1:] = np.minimum(sub, prev[1:] + 1)
        # chèn: cur[j] = min(cur[j], cur[j-1] + 1), tính dồn từ trái sang
        cur = np.minimum.accumulate(cur - np.arange(len(cur))) + np.arange(len(cur))
        prev = cur
    return int(prev.min())


def score_page(truth: list[str], got: list[str], extra: list[str] = ()) -> dict:
    got = [norm(g) for g in got if norm(g)]
    rows, junk_used = [], set()
    for line in truth:
        t = norm(line)
        if not got:
            rows.append({"truth": t, "got": "", "edits": len(t)})
            continue
        ranked = sorted(range(len(got)), key=lambda i: fuzz.partial_ratio(t, got[i]), reverse=True)[:4]
        best_i, best_d = None, len(t)
        for i in ranked:
            d = infix_distance(t, got[i])
            if d < best_d:
                best_i, best_d = i, d
        if best_i is not None and best_d < len(t):
            junk_used.add(best_i)
        rows.append({"truth": t, "got": got[best_i] if best_i is not None else "", "edits": min(best_d, len(t))})
    # dòng đọc ra mà không dòng đáp án nào dùng tới, và cũng không giống phần nào của đáp án: rác
    joined = " ".join(norm(t) for t in [*truth, *extra])
    junk = [g for i, g in enumerate(got) if i not in junk_used and fuzz.partial_ratio(g, joined) < 60]
    return {"lines": rows, "junk": junk}


def summarize(pages: list[dict], angles: list[float], n_pages: int) -> dict:
    summary = {}
    for angle in angles:
        rows = [r for page in pages if page["angle"] == angle for r in page["lines"]]
        edits, chars = sum(r["edits"] for r in rows), sum(len(r["truth"]) for r in rows)
        exact = sum(r["edits"] == 0 for r in rows)
        seconds = sum(page["seconds"] for page in pages if page["angle"] == angle)
        summary[f"{angle:g}"] = {"lines": len(rows), "exact": exact, "line_acc": round(exact / max(1, len(rows)), 4),
                                 "cer": round(edits / max(1, chars), 4),
                                 "junk_lines": sum(len(page["junk"]) for page in pages if page["angle"] == angle),
                                 "pages": sum(page["angle"] == angle for page in pages),
                                 "seconds_per_page": round(seconds / max(1, n_pages), 1)}
    return summary


def write(out: Path, weights: str, prepare: bool, summary: dict, pages: list[dict]) -> None:
    from trat.provenance import snapshot
    data = {"weights": weights, "prepare": prepare, "summary": summary, "env": snapshot(), "pages": pages}
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("golden", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    # Bắt buộc ghi rõ: model/releases.json ở máy thường lạc hậu so với cụm, lấy mặc định từ đó từng làm cả hai lần đo
    # chạy nhầm trat-ocr v1 trong khi cụm chạy v7.
    parser.add_argument("--weights", required=True, help="tệp .pth của VietOCR; bản đang chạy xem bằng scripts.live_models")
    parser.add_argument("--no-prepare", action="store_true", help="bỏ bước tiền xử lý trat.preprocess")
    parser.add_argument("--angles", default="0")
    parser.add_argument("--only", help="chỉ chạy các id này, ngăn bằng dấu phẩy")
    parser.add_argument("--resume", action="store_true",
                        help="giữ các trang đã đo trong tệp --out, đo tiếp phần còn lại")
    args = parser.parse_args()

    from server.engine import Engine
    from trat.preprocess import rotate

    weights = args.weights
    engine = Engine()
    labels = [json.loads(line) for line in (args.golden / "labels.jsonl").read_text(encoding="utf-8").splitlines()
              if line.strip()]
    if args.only:
        keep = set(args.only.split(","))
        labels = [item for item in labels if item["id"] in keep]
    angles = [float(a) for a in args.angles.split(",")]
    pages = []
    # Bench một lượt có tiền xử lý chạy hơn một giờ, nên kết quả ghi ra sau mỗi trang: tiến trình chết giữa chừng thì
    # chạy lại với --resume, những cặp trang và góc đã có trong tệp --out được giữ, không đo lại.
    if args.resume and args.out.exists():
        pages = json.loads(args.out.read_text(encoding="utf-8"))["pages"]
    done = {(page["id"], page["angle"]) for page in pages}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    for item in labels:
        path = next((args.golden / "pages").glob(f"{item['id']}.*"))
        original = Image.open(path).convert("RGB")
        for angle in angles:
            if (item["id"], angle) in done:
                continue
            image = original if angle == 0 else Image.fromarray(rotate(np.array(original), angle)[0])
            started = time.time()
            got = [line["text"] for line in engine.read_lines(image, weights, prepare=not args.no_prepare)]
            secs = time.time() - started
            unsure = set(item.get("unsure", []))
            result = score_page([line for i, line in enumerate(item["lines"]) if i not in unsure], got,
                                extra=[item["lines"][i] for i in unsure])
            page_cer = sum(r["edits"] for r in result["lines"]) / max(1, sum(len(r["truth"]) for r in result["lines"]))
            print(f"{item['id']} góc {angle:g}: CER {page_cer:.3f}, {secs:.1f} giây", flush=True)
            steps = {k: round(v, 2) if isinstance(v, float) else v for k, v in getattr(engine, "timings", {}).items()}
            pages.append({"id": item["id"], "angle": angle, "cer": round(page_cer, 4), "seconds": round(secs, 1),
                          "steps": steps, **result})
            write(args.out, weights, not args.no_prepare, summarize(pages, angles, len(labels)), pages)
    summary = summarize(pages, angles, len(labels))
    write(args.out, weights, not args.no_prepare, summary, pages)
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
