# 0001: Train trên máy có GPU bằng một worker tự hỏi máy chủ

Ngày 28/11/2026, chủ repo đã duyệt.

## Bài toán

Web lab chạy trên máy chủ chỉ có CPU, còn `scripts/finetune.py` cần GPU. GPU duy nhất nằm trên laptop của người train,
laptop ấy ở sau NAT và không lúc nào cũng bật. Máy chủ gọi được ra ngoài, laptop gọi được tới máy chủ qua tên miền,
nhưng máy chủ không gọi vào laptop được.

## Các dự án đã làm việc này ra sao

- **GitLab Runner** tự gửi `POST /api/v4/jobs/request` lên GitLab để xin việc. Không có việc thì GitLab trả 204, runner
  hỏi lại; bật long polling thì GitLab giữ request tới khi có việc hoặc hết hạn chờ.
  [Long polling](https://docs.gitlab.com/ci/runners/long_polling/)
- **ClearML agent** là tiến trình chạy mãi trên máy có GPU, hỏi một hay nhiều hàng đợi qua API của ClearML, lấy việc
  kế tiếp theo thứ tự, dựng môi trường, chạy code và gửi tiến độ về máy chủ.
  [Workers and Queues](https://clear.ml/docs/latest/docs/fundamentals/agents_and_queues/)
- **Label Studio ML backend** đi chiều ngược lại: Label Studio gửi webhook tới URL của backend mỗi khi có annotation mới,
  backend train trong hàm `fit` và đọc dữ liệu qua API của Label Studio bằng API key.
  [Integrate Label Studio into your machine learning pipeline](https://labelstud.io/guide/ml)

Cách của Label Studio cần máy chủ gọi được tới máy train, nên không hợp. GitLab Runner và ClearML agent cùng một kiểu:
máy train chủ động hỏi, máy chủ chỉ trả lời.

## Quyết định

Làm theo kiểu GitLab Runner và ClearML agent, rút gọn cho một hàng đợi và một worker:

- `tools/gpu_worker.py` chạy trên máy có GPU, mười giây hỏi máy chủ một lần (`POST /api/worker/claim`). Chưa cần long
  polling, vì mỗi lần hỏi chỉ đọc vài dòng SQLite.
- Có việc thì worker tải một tệp tar gồm danh sách train, val và mọi ảnh trong đó, chạy `scripts.finetune` như khi
  train ngay trên laptop, năm giây gửi log một lần, xong thì gửi `model.pth` và nhật ký train lên.
- Máy chủ ghi model vào `model/vietocr/`, ghi model học bộ nào, rồi xếp việc chấm điểm trên các tập test như khi train
  tại chỗ.
- Worker xác thực bằng token trong header `Authorization`, như runner token của GitLab hay API key của Label Studio.
  Token không cho vào các trang của người dùng, phiên đăng nhập của người dùng cũng không gọi được API của worker.
- Người dùng bấm Dừng thì máy chủ đánh dấu việc đã dừng, worker biết ở lần gửi log kế tiếp và tắt tiến trình train.
  Worker im lặng quá mười phút thì máy chủ coi việc là hỏng.

Code nằm ở `server/worker.py` (API) và `tools/gpu_worker.py` (worker).
