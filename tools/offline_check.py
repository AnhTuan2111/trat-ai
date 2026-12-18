"""Kiểm tra lab chạy được khi không có mạng: cắt mọi kết nối ra ngoài máy rồi chạy ba việc của server/engine.py (ocr,
fields, seal) trên một trang, cộng model tìm vùng ký của trat-sign-layout khi model/signzone/zones.pt có sẵn.

    python tools/offline_check.py <ảnh trang>

Socket và tra DNS tới địa chỉ khác 127.0.0.1 đều bị chặn và đếm lại. Kết thúc in số lần định ra mạng; khác 0 là có
thư viện còn gọi ra ngoài (PaddleX hỏi máy chủ model, VietOCR tải cấu hình từ vocr.vn...), mã thoát 1.
Model phải tải sẵn từ trước (lần chạy đầu có mạng), script này không tải gì.
"""
import socket
import sys
import time
from pathlib import Path

LOCAL = ("127.0.0.1", "::1", "localhost", None)
blocked: list[str] = []

_connect = socket.socket.connect
_getaddrinfo = socket.getaddrinfo


def _guard_connect(self, address):
    host = address[0] if isinstance(address, tuple) else str(address)
    if host not in LOCAL:
        blocked.append(f"connect {address}")
        raise OSError("mạng bị cắt để kiểm tra chạy không cần mạng")
    return _connect(self, address)


def _guard_getaddrinfo(host, *args, **kwargs):
    if host not in LOCAL:
        blocked.append(f"dns {host}")
        raise socket.gaierror("mạng bị cắt để kiểm tra chạy không cần mạng")
    return _getaddrinfo(host, *args, **kwargs)


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    socket.socket.connect = _guard_connect
    socket.getaddrinfo = _guard_getaddrinfo

    root = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(root))
    from PIL import Image

    from server.engine import Engine

    engine = Engine()
    image = Image.open(sys.argv[1]).convert("RGB")
    for task in ("ocr", "fields", "seal"):
        started = time.time()
        result = engine.run(task, image, None, None)
        print(f"{task}: {result.get('summary', '')}, {time.time() - started:.1f} giây")
    zones_model = root / "model" / "signzone" / "zones.pt"
    if zones_model.exists():
        from trat.signlayout import ZoneModels, host_jpeg, zones

        started = time.time()
        found, _ = zones(ZoneModels(), zones_model, None, [{"page": 1, "hasText": False, "lines": []}],
                         [host_jpeg(image)], 1)
        print(f"sign-layout: {len(found)} vùng, {time.time() - started:.1f} giây")

    print(f"số lần định ra mạng: {len(blocked)}")
    for item in blocked:
        print(f"  {item}")
    return 1 if blocked else 0


if __name__ == "__main__":
    sys.exit(main())
