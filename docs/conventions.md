# Quy ước

## Dữ liệu

- Tệp label: mỗi dòng một ảnh, dạng `<đường dẫn ảnh tính từ thư mục gốc của bộ>\t<chữ>`.
- Split của một bộ label lấy theo tên tệp (`*_train`, `*_val`, `*_test`, `*_test_scan`, `truth`; tệp tên `labels` là
  nháp), hoặc do người gán trên web lab, lưu trong cài đặt `set_roles`.
- Chia theo văn bản. Các dòng cùng một văn bản giống nhau về phông, cỡ chữ, độ mờ khi scan; chia chúng sang cả train
  lẫn test thì điểm test đẹp hơn thực tế.
- Nháp là chữ model tự đọc, chưa ai kiểm tra. Nháp không bao giờ dùng để train hay chấm điểm.

## Model

- Không commit weights. Model fine-tune là `model/vietocr/<tên>.pth`, bên cạnh có `<tên>.pth.json` ghi các bộ train và val.
- Mỗi dòng trong `experiments/scores/all.txt` có dạng `<model> <tập test> CER x% (...)`.

## Cấu hình

- Cấu hình ở máy nằm trong `.env`, chép từ `.env.example`. Cấu hình CI nằm trong CI/CD variables, cùng tên biến.
- Model nằm hết trong `model/` (git-ignore): `model/paddlex/` cho PaddleOCR, `model/vietocr/` cho VietOCR. Không đoạn
  code nào gọi ra mạng lúc chạy.
- Model kém hơn model đang dùng trên cùng tập test thì xoá, chỉ giữ điểm của nó trong `experiments/scores/all.txt`.

## Code

- Python 3.12. Thư viện ở `trat/`, lệnh ở `scripts/`, chạy từ thư mục gốc bằng `python -m scripts.<tên>`.
- Script không import script khác; phần dùng chung đưa vào `trat/`.
- Web: TypeScript strict, `npm run build` phải qua.
