"""So hai tệp kết quả chấm, và chặn lại khi hai lần đo chạy ở hai môi trường khác nhau (issue #57).

    python -m scripts.cmp_scores <model đang so> <kết quả cũ.json> <kết quả mới.json>

Ví dụ:

    python -m scripts.cmp_scores trat-extract out/extract_v4.json out/extract_v5.json

Mỗi tệp kết quả phải có khoá "env" do trat.provenance.snapshot() ghi lúc chấm. Thiếu "env" thì không biết lần đo ấy
chạy model nào, nên script dừng chứ không in bảng: một bảng so sai còn hại hơn không có bảng.

Mọi model khác model đang so mà lệch bản thì script in chỗ lệch rồi dừng với mã 1. Muốn xem bảng dù lệch thì thêm
--force, bảng in ra sẽ mang dòng cảnh báo.
"""
import argparse
import json
import sys
from pathlib import Path

from trat.provenance import compare, fingerprint


def numbers(data: dict) -> dict[str, tuple[int, int]]:
    """Số trúng trên tổng của từng phép đo, đọc được cả dạng của bench_extract ("fields": {k: {hit, total}}) lẫn dạng
    danh sách {name, value, detail} mà scripts.release dùng."""
    if isinstance(data.get("fields"), dict):
        return {k: (v["hit"], v["total"]) for k, v in data["fields"].items() if isinstance(v, dict) and "hit" in v}
    if isinstance(data.get("scores"), list):
        return {row["name"]: (row["value"], 1) for row in data["scores"]}
    if isinstance(data.get("groups"), dict):
        stats = data["groups"].get("all", {}).get("stats", {})
        return {k: (v[0], v[1]) for k, v in stats.items()}
    raise SystemExit("không nhận ra dạng tệp kết quả; cần 'fields', 'scores' hay 'groups'")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("model", help="model đang đem ra so, ví dụ trat-extract")
    parser.add_argument("old", type=Path)
    parser.add_argument("new", type=Path)
    parser.add_argument("--force", action="store_true", help="in bảng dù hai lần đo khác môi trường")
    args = parser.parse_args()

    left = json.loads(args.old.read_text(encoding="utf-8"))
    right = json.loads(args.new.read_text(encoding="utf-8"))
    for name, data in ((args.old, left), (args.new, right)):
        if "env" not in data:
            raise SystemExit(f"{name} không có khoá 'env': chấm lại bằng script đã ghi trat.provenance.snapshot()")

    notes = compare(left["env"], right["env"], args.model)
    if notes:
        print("Hai lần đo không cùng môi trường:")
        for note in notes:
            print(" -", note)
        if not args.force:
            print("\nChấm lại cho cùng môi trường, hay thêm --force nếu biết rõ mình đang làm gì.")
            sys.exit(1)
        print()

    print(f"{args.model}: {fingerprint(left['env'], args.model)}  ->  {fingerprint(right['env'], args.model)}")
    old_rows, new_rows = numbers(left), numbers(right)
    width = max(len(k) for k in new_rows) + 2
    for key in new_rows:
        a, b = old_rows.get(key), new_rows[key]
        before = f"{a[0]}/{a[1]}" if a else "chưa đo"
        print(f"{key:<{width}}{before:>12}{f'{b[0]}/{b[1]}':>12}")
    if notes:
        print("\nBảng trên so hai lần đo khác môi trường, nên chênh lệch không chỉ do model đang so.")


if __name__ == "__main__":
    main()
