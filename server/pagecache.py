"""Giữ kết quả OCR của trang vừa đọc, để trang gửi lại không phải đọc lần nữa (issue #67).

Hệ thống gọi Trát hay gửi cùng một trang hai lần: lúc người dùng tải tệp lên thì chạy OCR nền để tìm kiếm, rồi bấm bóc tách thì đọc
lại từ đầu. Đo ngày 24/12/2026 với 12 tờ khai, 25 trang mà trat-ocr nhận 50 lần gọi, hai lượt giành CPU của nhau nên mỗi tờ lâu gần gấp đôi.

Lần gọi tới sau với cùng ảnh và cùng bản model thì lấy kết quả có sẵn; trang đang đọc dở thì chờ lượt đang đọc. Kết quả chỉ nằm trong
RAM, tối đa `size` trang, mỗi trang giữ `ttl` giây rồi bỏ, không ghi ra đĩa. Khoá là mã băm của ảnh, nên phải có đúng ảnh đó mới
lấy được chữ của nó. TRAT_OCR_CACHE=0 để tắt, như khi đo tốc độ.
"""
import copy
import os
import threading
import time
from collections import OrderedDict
from concurrent.futures import Future


class PageCache:
    def __init__(self, size: int = 200, ttl: float = 1800):
        self.size, self.ttl = size, ttl
        self._lock = threading.Lock()
        self._pages: OrderedDict[object, tuple[float, Future]] = OrderedDict()

    def _claim(self, key) -> tuple[Future, bool]:
        """(kết quả sẽ có của trang, lượt gọi này có phải tự đọc không)."""
        now = time.monotonic()
        with self._lock:
            for old in [k for k, (at, page) in self._pages.items() if page.done() and now - at > self.ttl]:
                del self._pages[old]
            if key in self._pages:
                self._pages.move_to_end(key)
                return self._pages[key][1], False
            page = Future()
            self._pages[key] = (now, page)
            while len(self._pages) > self.size:
                self._pages.popitem(last=False)
            return page, True

    def get(self, key, read):
        """Kết quả của trang `key`; chưa có thì gọi read(). Trả bản sao, vì nơi gọi có thể sửa danh sách dòng."""
        if os.environ.get("TRAT_OCR_CACHE", "1") == "0":
            return read()
        while True:
            page, mine = self._claim(key)
            if mine:
                try:
                    result = read()
                except BaseException as error:
                    # đọc hỏng thì bỏ khỏi bộ nhớ, để lượt đang chờ và lượt sau tự đọc lại
                    with self._lock:
                        if self._pages.get(key, (0, None))[1] is page:
                            del self._pages[key]
                    page.set_exception(error)
                    raise
                page.set_result(result)
                return copy.deepcopy(result)
            if page.exception() is None:
                return copy.deepcopy(page.result())
