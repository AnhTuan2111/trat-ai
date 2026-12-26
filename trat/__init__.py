"""Thư viện của Trát: vẽ trang PDF, đọc lớp text, luật bố cục, nạp model đọc chữ, đọc phần đầu trang.

Script trong scripts/ và server/ đều import từ đây. Nạp gói này thì PaddleX không còn hỏi máy chủ model trước khi
dùng bản đã tải, nên mọi thứ chạy được khi không có mạng.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# thư mục chứa model/ và app_data/; mặc định là thư mục repo. Đặt TRAT_HOME để chạy thử trên bản sao mà không đụng dữ liệu thật
HOME = Path(os.environ.get("TRAT_HOME") or ROOT)

os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")
# model PaddleOCR nằm trong repo (model/paddlex, đã git-ignore) thay vì ~/.paddlex, để chép cả thư mục là mang theo model
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(HOME / "model" / "paddlex"))
