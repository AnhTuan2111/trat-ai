"""Các lần chạy thử (trang Chạy thử): chạy trên luồng nền, có tiến độ, dừng được, xong thì lưu cả kết quả để mở lại và so với lần khác.

Tiến độ nằm trong bộ nhớ của tiến trình; máy chủ khởi động lại giữa chừng thì lần đang chạy thành "stopped". Hai lần chạy cùng lúc là vừa:
OCR đã dùng hết CPU, chạy thêm chỉ làm lần nào cũng chậm.
"""
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from . import access, playground, releases, store

_pool = ThreadPoolExecutor(max_workers=2, thread_name_prefix="trial")
_live: dict[str, tuple[float, playground.Progress]] = {}
_guard = threading.Lock()


def _version(model: str) -> str | None:
    return (releases.active(model) or {}).get("version")


def _work(trial_id: str, started: float, progress: playground.Progress, job) -> None:
    status, result, error = "ok", None, None
    try:
        if progress.stop.is_set():
            raise playground.Stopped()
        result = job(progress)
        if result.pop("stopped", False):
            status = "stopped"
        # người thử bấm Dừng khi model đang chạy dở một bước: bước ấy không ngắt được, nhưng kết quả về muộn thì không nhận nữa
        elif progress.stop.is_set():
            status, result = "stopped", None
    except playground.Stopped:
        status = "stopped"
    except Exception as problem:
        if not isinstance(problem, ValueError):
            traceback.print_exc()
        status, error = "error", str(problem)[:500] or type(problem).__name__
    store.finish_trial(trial_id, status, round((time.time() - started) * 1000), result, error)
    with _guard:
        _live.pop(trial_id, None)


def start(model: str, job, file_id: str | None = None, input_id: str | None = None) -> dict:
    trial_id, progress, started = store.new_id(), playground.Progress(), time.time()
    store.add_trial(trial_id, model, file_id, input_id, _version(model))
    with _guard:
        _live[trial_id] = (started, progress)
    _pool.submit(_work, trial_id, started, progress, job)
    return get(trial_id)


def get(trial_id: str) -> dict | None:
    """Lần chạy kèm kết quả. Đang chạy thì thêm progress: các bước đã xong, bước đang làm, đã chờ bao lâu, và kết quả tạm nếu có."""
    with _guard:
        live = _live.get(trial_id)
    trial = store.get_trial(trial_id)
    if trial and trial["result"]:
        trial["result"].pop("fill_state", None)
    if trial and live and trial["status"] == "running":
        started, progress = live
        now = progress.now
        trial["progress"] = {"steps": list(progress.steps), "seconds": round(time.time() - started, 1), "stopping": progress.stop.is_set(),
                             "now": {"name": now["name"], "seconds": round(time.time() - now["since"], 1)} if now else None}
        trial["result"] = progress.partial if progress.partial and progress.partial.get("output") else None
    return trial


def stop(trial_id: str) -> None:
    with _guard:
        live = _live.get(trial_id)
    if live:
        live[1].stop.set()


def fill_state(trial_id: str) -> dict | None:
    trial = store.get_trial(trial_id)
    return ((trial or {}).get("result") or {}).get("fill_state")


def for_file(model: str, file: dict, page: int, original: Path, page_image, options: dict) -> dict:
    return start(model, lambda progress: playground.run_file(model, file, page, original, page_image, progress, options), file_id=file["id"])


def for_input(model: str, data: dict, options: dict, input_id: str, draft=None) -> dict:
    """draft: (tệp, đường dẫn gốc, hàm lấy ảnh trang) của dự thảo đính kèm trat-classify, nếu có."""
    def job(progress: playground.Progress) -> dict:
        text = ""
        if draft:
            file, original, page_image = draft
            pages = list(range(min(file["pages"], playground.MAX_TEXT_PAGES)))
            if not file["has_text"]:
                pages = sorted({0, file["pages"] - 1})  # như trat-extract: trang đầu và trang ký là đủ
            text = playground.file_text(progress, file, original, page_image, pages)[0]
        return playground.run_data(model, data, progress, options, text)
    return start(model, job, input_id=input_id)


def paused(model: str) -> bool:
    return model in access.paused_models()
