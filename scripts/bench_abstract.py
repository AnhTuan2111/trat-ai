"""Chấm trat-classify khi đầu vào chỉ có trích yếu, như lúc soạn văn bản đi chưa có dự thảo (issue #11).

    python -m scripts.bench_abstract datasets/docs --split datasets/docs/split-v5.json \
        --model model/doc/type-abstract-v1 --out experiments/scores/abstract_bench.json

Hai cột trên tập test của cổng Chính phủ, mỗi văn bản chỉ đưa trường summary trong meta.jsonl:
- "v4": model loại đọc cả văn bản (model/doc/type-v4), cách trat-classify làm trước issue #11.
- "classify": server.provider.classify như máy chủ chạy bây giờ: luật tên loại ở đầu trích yếu, luật "V/v", rồi model
  trích yếu với ngưỡng tin cậy; dưới ngưỡng thì không gợi ý (null).
Danh mục loại gửi kèm là mọi loại có trên cổng, bộ tự viết thêm Báo cáo, Tờ trình, Kế hoạch. Thêm một bộ trích yếu tự viết cho Báo cáo, Tờ trình, Kế hoạch, ba loại
cổng gần như không có; kết quả bộ đó là dữ liệu tự viết, không phải văn bản thật.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from server import provider
from trat.docmodel import DocModels
from trat.provenance import snapshot

# Tự viết, theo cách cán bộ hay gõ trích yếu văn bản đi; đáp án là loại đứng đầu
WRITTEN = [
    ("Báo cáo tình hình tín dụng quý III năm 2026", "Báo cáo"),
    ("Báo cáo kết quả thực hiện nhiệm vụ năm 2026 và phương hướng năm 2027", "Báo cáo"),
    ("Báo cáo sơ kết 6 tháng đầu năm công tác cải cách hành chính", "Báo cáo"),
    ("bao cao tin dung quy 3", "Báo cáo"),
    ("Tờ trình về việc phê duyệt dự toán mua sắm thiết bị năm 2027", "Tờ trình"),
    ("Tờ trình đề nghị ban hành Quy chế làm việc của Chi nhánh", "Tờ trình"),
    ("Kế hoạch tổ chức Hội nghị tổng kết năm 2026", "Kế hoạch"),
    ("Kế hoạch kiểm tra nội bộ năm 2027", "Kế hoạch"),
    ("V/v cử cán bộ tham dự tập huấn nghiệp vụ", "Công văn"),
    ("Về việc thành lập Tổ công tác triển khai hệ thống quản lý văn bản", "Quyết định"),
    ("Ban hành Quy chế chi tiêu nội bộ năm 2027", "Quyết định"),
    ("Kết luận của Giám đốc tại cuộc họp giao ban tháng 11", "Thông báo"),
]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--split", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True, help="thư mục model trích yếu do scripts.train_doc --task abstract ghi")
    parser.add_argument("--full", type=Path, default=Path("model/doc/type-v4"), help="model loại đọc cả văn bản để so")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    provider.abstract_dir = lambda: args.model
    meta = [json.loads(line) for line in (args.folder / "meta.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    test = set(json.loads(args.split.read_text(encoding="utf-8"))["test"])
    rows = [(m["summary"], m["type"]) for m in meta if m["docid"] in test and m.get("summary", "").strip()]
    catalog = sorted({m["type"] for m in meta})
    full = DocModels()

    def score(cases, catalog):
        out = {"v4": Counter(), "classify": Counter()}
        wrong = []
        for abstract, truth in cases:
            name, _ = full.doc_type(args.full, abstract, "")
            out["v4"]["right" if name == truth else "wrong"] += 1
            got = (provider.classify({"abstract": abstract, "text": "", "catalogs": {"docTypes": catalog}}, [])["docType"] or {}).get("value")
            out["classify"]["null" if got is None else "right" if got == truth else "wrong"] += 1
            if got is not None and got != truth:
                wrong.append([abstract, truth, got])
        return {k: dict(v, n=len(cases)) for k, v in out.items()}, wrong

    report = {}
    report["portal"], wrong = score(rows, catalog)
    report["portal_wrong"] = Counter(f"{t} -> {g}" for _, t, g in wrong).most_common(15)
    # danh mục của một cơ quan có thêm ba loại này, như danh mục hệ thống gửi kèm
    report["written"], report["written_wrong"] = score(WRITTEN, catalog + ["Báo cáo", "Kế hoạch", "Tờ trình"])
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps({**report, "env": snapshot()}, ensure_ascii=False, indent=1), encoding="utf-8")
    for part in ("portal", "written"):
        print(part, json.dumps(report[part], ensure_ascii=False))
    print("written_wrong", report["written_wrong"])


if __name__ == "__main__":
    main()
