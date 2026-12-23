"""Gọi Trát qua /v1 cho mọi ca trong golden dataset của các tác vụ mới (issue #68), ghi kết quả thô và số giây từng ca.

Thư mục golden có một thư mục con cho mỗi tác vụ, trong đó cases.json là các ca: dữ liệu gửi đi cùng nhãn gõ tay.
trat-retention thêm periods.json (bảng thời hạn), trat-route thêm units.json (các phòng hay bộ). Mỗi ca gửi theo khuôn
của hệ thống quản lý văn bản, nhãn không gửi đi. Tóm tắt và soạn thảo chạy song song với các tác vụ còn lại, vì hai tác
vụ ấy dùng máy chủ language model riêng. TRAT_API_TOKEN là API key, TRAT_URL là địa chỉ Trát.

    python -m scripts.golden_run <golden> <thư mục ra> search route route_gov related retention summary draft
"""
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

URL = os.environ.get("TRAT_URL", "http://127.0.0.1:8000") + "/v1/chat/completions"
LLM_TASKS = ("summary", "draft")
SENT_PERIODS = 80  # hệ thống chỉ gửi 80 mục đầu của bảng thời hạn lưu trữ


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def requests(folder: Path, task: str):
    """Từng cặp (id ca, dữ liệu gửi đi)."""
    cases = read(folder / "cases.json")
    if task.startswith("search"):  # search_b là bộ câu hỏi để dành, cùng khuôn
        for i, case in enumerate(cases["cases"]):
            yield str(i), {"q": case["q"], **{k: cases[k] for k in ("today", "kinds", "criteria")}}
        return
    periods = read(folder / "periods.json")[:SENT_PERIODS] if task == "retention" else None
    units = read(folder / "units.json") if task in ("route", "route_gov") else None
    for case in cases:
        if task == "retention":
            data = {"doc": case["doc"], "periods": periods}
        elif units:
            data = {"doc": case["doc"], "candidates": units}
        elif task == "related":
            sent = [{k: v for k, v in c.items() if k not in ("label", "sim")} for c in case["candidates"]]
            data = {"doc": case["doc"], "candidates": sent}
        elif task == "summary":
            data = case["doc"]
        else:
            data = case["data"]
        yield case["id"], data


def call(model: str, data: dict) -> dict:
    text = "<du_lieu>\n" + json.dumps(data, ensure_ascii=False) + "\n</du_lieu>"
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": text}]}).encode()
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["TRAT_API_TOKEN"]}
    out = error = None
    started = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(URL, body, headers), timeout=170) as reply:
            out = json.loads(json.loads(reply.read())["choices"][0]["message"]["content"])
    except urllib.error.HTTPError as e:
        error = f"{e.code} {e.read()[:200].decode(errors='replace')}"
    except (OSError, ValueError, KeyError) as e:
        error = repr(e)[:200]
    return {"seconds": round(time.time() - started, 2), "error": error, "out": out}


def run(golden: Path, target: Path, tasks: list[str]) -> None:
    for task in tasks:
        started, count = time.time(), 0
        with (target / f"{task}.jsonl").open("w", encoding="utf-8") as file:
            for case_id, data in requests(golden / task, task):
                row = {"id": case_id, **call("trat-" + task.split("_")[0], data)}
                file.write(json.dumps(row, ensure_ascii=False) + "\n")
                file.flush()
                count += 1
        print(f"{task}: {count} ca, {time.time() - started:.0f} giây", flush=True)


def main() -> None:
    golden, target, tasks = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3:]
    target.mkdir(parents=True, exist_ok=True)
    groups = [[t for t in tasks if t not in LLM_TASKS], [t for t in tasks if t in LLM_TASKS]]
    threads = [threading.Thread(target=run, args=(golden, target, group)) for group in groups if group]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()


if __name__ == "__main__":
    main()
