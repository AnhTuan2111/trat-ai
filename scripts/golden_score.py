"""Chấm kết quả thô của scripts.golden_run so với nhãn gõ tay (issue #68).

    python -m scripts.golden_score <golden> <thư mục kết quả> <tác vụ> [-v]

-v in từng ca sai để đọc lại. Cách tính:

    search     câu đúng trọn khi loại sổ, bộ lọc, từ khoá, tìm trong nội dung đều đúng; nhãn cho phép vài cách ghi
    route      nơi chủ trì đứng đầu (top1), nằm trong ba gợi ý (top3)
    retention  chọn một mục chấp nhận được trong các mục hệ thống gửi (80 mục đầu bảng)
    related    gợi ý đúng trên số gợi ý, và cặp liên quan được gợi ý (mỗi ca tính tối đa 5); cặp nhãn U không tính
    summary    thời hạn trả về so với thời hạn ghi rõ ngày trong văn bản; câu chữ phải đọc bằng mắt

Soạn thảo không chấm được bằng script, đọc từng bản nháp trong tệp kết quả.
"""
import json
import re
import statistics
import sys
import unicodedata
from pathlib import Path


def fold(text) -> str:
    text = unicodedata.normalize("NFD", str(text).lower().replace("đ", "d"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(re.sub(r"[^\w/.\-]", " ", text).split())


def search(cases: dict, rows: dict, wrong) -> dict:
    parts = {"kind": 0, "filters": 0, "keywords": 0, "fullText": 0}
    exact = 0
    for i, case in enumerate(cases["cases"]):
        out = rows[str(i)]["out"] or {}
        extra = [(f["key"], fold(f["value"])) for f in out.get("filters") or []]
        missing = []
        for want in case["filters"]:
            accepted = [fold(v) for v in want["any"]]
            hit = next((f for f in extra if f[0] == want["key"] and f[1] in accepted), None)
            if hit:
                extra.remove(hit)
            else:
                missing.append(f"{want['key']}={want['any'][0]}")
        words = fold(out["keywords"]) if out.get("keywords") else None
        right = {"kind": out.get("kind") in case["kind"], "filters": not missing and not extra,
                 "keywords": words in [fold(w) if w else None for w in case["keywords"]],
                 "fullText": bool(out.get("fullText")) == case["fullText"]}
        for part, ok in right.items():
            parts[part] += ok
        exact += all(right.values())
        if not all(right.values()):
            wrong(case["q"], "thiếu", missing, "thừa", extra, "loại sổ", out.get("kind"), "từ khoá", out.get("keywords"))
    total = len(cases["cases"])
    return {"exact": [exact, total], **{part: [count, total] for part, count in parts.items()}}


def route(cases: list, rows: dict, wrong) -> dict:
    first = three = 0
    for case in cases:
        ids = [item["id"] for item in (rows[case["id"]]["out"] or {}).get("items", [])]
        first += ids[:1] == [case["primary"]]
        three += case["primary"] in ids[:3]
        if ids[:1] != [case["primary"]]:
            wrong(case["id"], case["primary"], "gợi ý", ids, case["doc"]["abstract"][:110])
    return {"top1": [first, len(cases)], "top3": [three, len(cases)]}


def retention(cases: list, rows: dict, wrong) -> dict:
    result = {}
    for group in sorted({case["group"] for case in cases}):
        chosen = [case for case in cases if case["group"] == group]
        right = 0
        for case in chosen:
            got = (rows[case["id"]]["out"] or {}).get("id")
            right += got in case["ok_first80"]
            if got not in case["ok_first80"]:
                wrong(group, case["id"], "nhận", case["ok_first80"], "chọn", got, case["doc"]["abstract"][:110])
        result[group] = [right, len(chosen)]
    return result


def related(cases: list, rows: dict, wrong) -> dict:
    right = false = unclear = wanted = silent = nothing = 0
    for case in cases:
        labels = {c["id"]: c["label"] for c in case["candidates"]}
        got = [labels[item["id"]] for item in (rows[case["id"]]["out"] or {}).get("items", [])]
        relevant = min(5, list(labels.values()).count("R"))
        right += got.count("R")
        false += got.count("0")
        unclear += got.count("U")
        wanted += relevant
        if not relevant:
            nothing += 1
            silent += "0" not in got
        if got.count("0") or got.count("R") < relevant:
            wrong(case["id"], case["doc"]["abstract"][:90], f"đúng {got.count('R')}/{relevant}, nhầm {got.count('0')}")
    # precision bỏ qua gợi ý nhãn U (chưa rõ liên quan hay không); precision_strict tính chúng là sai, nên đây mới là
    # số nói đúng cái người dùng thấy trên màn hình (issue #69)
    return {"precision": [right, right + false], "precision_strict": [right, right + false + unclear],
            "recall": [right, wanted], "quiet_when_none": [silent, nothing]}


def summary(cases: list, rows: dict, wrong) -> dict:
    right = false = missed = 0
    right_all = missed_all = wanted_all = 0
    for case in cases:
        got = {a["deadline"] for a in (rows[case["id"]]["out"] or {}).get("actions", []) if a.get("deadline")}
        want, loose = set(case["strict"]), set(case["loose"])
        right += len(got & want)
        false += len(got - want - loose)
        missed += len(want - got)
        right_all += len(got & (want | loose))
        missed_all += len((want | loose) - got)
        wanted_all += len(want | loose)
        if got - want - loose or want - got:
            wrong(case["id"], "sai", sorted(got - want - loose), "sót", sorted(want - got))
    # deadline_right chỉ đếm thời hạn ghi rõ ngày; thời hạn chỉ ghi tháng, quý, năm hay ngày diễn ra sự kiện nằm trong
    # nhóm loose, trước đây không tính sai cũng không tính sót, nên bản tóm tắt sót chúng mà điểm vẫn tròn (issue #69)
    return {"deadline_right": right, "wrong": false, "missed": missed,
            "deadline_right_all": [right_all, wanted_all], "missed_all": missed_all}


SCORERS = {"search": search, "route": route, "route_gov": route, "retention": retention, "related": related,
           "summary": summary}


def main() -> None:
    golden, results, task = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    cases = json.loads((golden / task / "cases.json").read_text(encoding="utf-8"))
    lines = (results / f"{task}.jsonl").read_text(encoding="utf-8").splitlines()
    rows = {row["id"]: row for row in map(json.loads, lines)}
    wrong = print if "-v" in sys.argv else lambda *_: None
    seconds = [row["seconds"] for row in rows.values()]
    print(json.dumps({"task": task, "cases": len(rows), "errors": sum(row["error"] is not None for row in rows.values()),
                      "median_s": statistics.median(seconds), "max_s": max(seconds),
                      **SCORERS[task](cases, rows, wrong)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
