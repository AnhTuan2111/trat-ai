"""Chia việc của torch cho nhiều nhân CPU: mỗi nhóm nhân làm trọn một việc, nhiều việc chạy cùng lúc.

Các model của Trát nhận những việc nhỏ và rời nhau: một dòng chữ, một cặp văn bản. Dồn mọi nhân vào một việc nhỏ thì các
nhân chủ yếu ngồi chờ nhau, nên ở đây mỗi việc chỉ chạy một hai nhân, và nhiều việc chạy cùng lúc. Đo ngày 23/12/2026 trên
cụm, giới hạn 12 nhân: đọc 45 dòng chữ từ 10,6 giây xuống khoảng 7 giây, chấm 12 cặp văn bản từ 20,6 giây xuống 11,7 giây,
chữ và điểm giống hệt.
server/engine.py (đọc dòng) và trat/relatedmodel.py (chấm cặp văn bản) dùng lớp Pool.
"""
import os
import threading
from concurrent.futures import ThreadPoolExecutor

_busy = {"maps": 0}  # số Pool.map đang chạy trong cả tiến trình
_busy_lock = threading.Lock()


def cpu_threads() -> int:
    """Số nhân được dùng. Trong container, os.cpu_count() trả số nhân của cả máy chứ không phải limits.cpu, nên cấu hình
    deploy đặt OMP_NUM_THREADS bằng limits.cpu và máy chủ đọc lại biến ấy."""
    value = os.environ.get("OMP_NUM_THREADS", "")
    return int(value) if value.isdigit() and int(value) > 0 else min(6, os.cpu_count() or 1)


def full_threads() -> None:
    """Trả thread đang gọi về mức dùng hết số nhân. Trong lúc Pool.map chạy, torch ghi mức thấp của nó làm mặc định cho thread
    mở sau; thread phục vụ request sinh ra vào lúc ấy sẽ chạy một nhân mãi nếu không gọi hàm này."""
    import torch
    if torch.get_num_threads() != cpu_threads():
        torch.set_num_threads(cpu_threads())


class Pool:
    """workers việc chạy cùng lúc, mỗi việc dùng threads nhân."""

    def __init__(self, workers: int, threads: int):
        import torch
        self.threads = threads
        self.pool = ThreadPoolExecutor(workers, initializer=lambda: torch.set_num_threads(threads))

    def map(self, work, items: list) -> list:
        """Kết quả của work(item) theo thứ tự của items; việc nặng nên đứng trước để cuối đợt các nhân không phải chờ."""
        import torch
        # số thread của MKL là chung cho cả tiến trình, nên hạ xuống trong lúc chạy; để nguyên thì mỗi việc lại mở đủ mọi
        # nhân rồi giẫm lên nhau
        with _busy_lock:
            _busy["maps"] += 1
            torch.set_num_threads(self.threads)
        try:
            return list(self.pool.map(work, items))
        finally:
            # hai trang đọc gối đầu nhau thì đợt xong trước không được trả mức cao lại, vì đợt kia còn đang chạy
            with _busy_lock:
                _busy["maps"] -= 1
                if not _busy["maps"]:
                    torch.set_num_threads(cpu_threads())
