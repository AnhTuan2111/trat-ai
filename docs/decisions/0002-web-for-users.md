# 0002: Web chỉ cho người dùng, train và phát hành model làm ở máy train

Ngày 29/11/2026, issue #9. Thay [0001](0001-gpu-worker.md).

## Bối cảnh

Web của Trát lúc đầu là web lab: tải tệp, gắn label, dựng dataset, train qua GPU worker, chấm điểm, chọn model mặc định.
Người mở web bây giờ là người ngoài nhóm train: họ muốn chạy thử các model `trat-*`, lấy API key cho hệ thống của họ,
xem điểm và lịch sử phát hành. Phần lab thì chỉ nhóm train dùng, mà nó lại mở thêm nhiều đường API trên máy chủ chạy
cho người ngoài gọi.

## Quyết định

- Web còn bốn trang: Chạy thử, Model, Benchmark, API key. Trang Tệp, Dataset, Gắn label, Experiment, Hàng chờ, Đánh
  giá bị bỏ cùng API của chúng. GPU worker (`server/worker.py`, `tools/gpu_worker.py`) cũng bỏ.
- Gắn label, train, chấm điểm chạy bằng các lệnh trong `scripts/` trên máy train, như lượt train BamiBERT đã làm.
- Phát hành model bằng `scripts/release.py`: chép model vào `model/releases/<model>/<phiên bản>/` trên máy chủ và ghi
  `model/releases.json`. Máy chủ đọc lại tệp này ở request sau, nên phát hành hay quay lại bản cũ không cần restart
  hay build image. Trang Model, Benchmark đọc từ tệp đó.
- `/v1` nhận key tạo trên trang API key (máy chủ lưu bản băm SHA-256) và key trong biến `TRAT_API_TOKEN`. Mỗi request
  ghi giờ, key, model, thời gian, mã lỗi vào bảng `api_calls` để trang Benchmark có số liệu thật; không ghi nội dung.

## Hệ quả

- Train một model mới cần ngồi ở máy có GPU, không bấm từ web được nữa.
- Code của web lab và GPU worker còn trong lịch sử Git nếu cần lấy lại.
