"""Test server/pagecache.py: trang gửi lại không đọc lần nữa, trang đang đọc thì chờ, đọc hỏng thì đọc lại. Không cần model.

    python -m scripts.test_page_cache
"""
import threading
import time

from server.pagecache import PageCache


def test_same_page_is_read_once():
    cache, reads = PageCache(), []

    def read():
        reads.append(1)
        return [{"text": "a"}], "a"

    lines, _ = cache.get("k", read)
    lines[0]["text"] = "sửa"  # nơi gọi sửa kết quả của mình thì lần sau vẫn ra chữ gốc
    assert cache.get("k", read) == ([{"text": "a"}], "a") and len(reads) == 1
    cache.get("khác", read)
    assert len(reads) == 2


def test_waits_for_the_running_read():
    cache, reads, out = PageCache(), [], []

    def read():
        reads.append(1)
        time.sleep(0.2)
        return "chữ"

    threads = [threading.Thread(target=lambda: out.append(cache.get("k", read))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert out == ["chữ"] * 5 and len(reads) == 1


def test_failed_read_is_not_kept():
    cache, reads, out = PageCache(), [], []

    def read():
        reads.append(1)
        time.sleep(0.1)
        if len(reads) == 1:
            raise RuntimeError("hỏng")
        return "chữ"

    def ask():
        try:
            out.append(cache.get("k", read))
        except RuntimeError:
            out.append("lỗi")

    threads = [threading.Thread(target=ask) for _ in range(3)]
    for t in threads:
        t.start()
        time.sleep(0.02)
    for t in threads:
        t.join()
    assert sorted(out) == ["chữ", "chữ", "lỗi"] and len(reads) == 2


def test_size_and_age_limits():
    cache, reads = PageCache(size=2, ttl=0.1), []

    def read():
        reads.append(1)
        return len(reads)

    for key in "abc":
        cache.get(key, read)
    assert cache.get("a", read) == 4  # đã bị đẩy ra vì chỉ giữ hai trang
    time.sleep(0.15)
    assert cache.get("a", read) == 5  # quá hạn


if __name__ == "__main__":
    for name, test in list(globals().items()):
        if name.startswith("test_"):
            test()
            print("qua", name)
