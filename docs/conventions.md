# Quy ước

## Dữ liệu

- Dataset là một tệp label: mỗi dòng một ảnh, dạng `<đường dẫn ảnh tính từ thư mục gốc của dataset>\t<chữ>`. Thư
  mục gốc là thư mục chứa tệp label.
- Split của một dataset lấy theo tên tệp (`*_train`, `*_val`, `*_test`, `*_test_scan`, `truth`). Tệp tên `labels` là
  nháp.
- Train, val, test chia theo văn bản, không theo dòng. Các dòng cùng một văn bản giống nhau về phông, cỡ chữ, độ mờ
  khi scan; chia chúng sang cả train lẫn test thì điểm test đẹp hơn thực tế.
- Nháp là chữ model tự đọc, chưa ai kiểm tra. Nháp không bao giờ dùng để train hay chấm điểm.

## Model

- Không commit weights. Model fine-tune là `model/vietocr/<tên>.pth`, bên cạnh có `<tên>.pth.json` ghi các dataset
  train và val.
- Mỗi dòng trong `experiments/scores/all.txt` có dạng `<model> <tập test> CER x% (...)`.
- Mọi script chấm ghi khối `env` của `trat.provenance.snapshot()` vào tệp kết quả: bản đang dùng của từng model
  `trat-*` kèm md5 tệp weights thật sự nằm trên đĩa, commit của cây mã và việc còn thay đổi chưa commit hay không.
- So hai lần chấm thì chạy `python -m scripts.cmp_scores <model đang so> <cũ.json> <mới.json>`, không tự đọc hai tệp rồi
  so bằng mắt. Script dừng khi một model khác model đang so có bản khác nhau, vì khi ấy chênh lệch không nói lên điều gì
  về model đang so (issue #57).

## Cấu hình

- Cấu hình ở máy nằm trong `.env`, chép từ `.env.example`. Cấu hình CI nằm trong CI/CD variables, cùng tên biến.
- Model nằm hết trong `model/` (git-ignore): `model/paddlex/` cho PaddleOCR (hai thư mục `*_onnx` trong đó để chạy bằng ONNX Runtime), `model/vietocr/` cho VietOCR, `model/doc/`
  và `model/bamibert/` cho BamiBERT, `model/field/`, `model/embed/` cho e5-small, `model/signzone/` cho model tìm vùng
  ký. Bản đã phát hành nằm ở `model/releases/`, ghi trong `model/releases.json`. Gemma 4 E2B của `trat-form`,
  `trat-chat` không nằm ở đây: pod `trat-llm` tải nó từ Hugging Face mỗi lần khởi động
  (`deploy/k8s/trat-llm.yaml`), là chỗ duy nhất còn cần mạng và chỉ tạm thời, tới khi đóng được model vào image. Ngoài
  chỗ đó, sau lần tải model đầu tiên, không đoạn code nào gọi ra mạng lúc chạy.
- Model kém hơn model đang dùng trên cùng tập test thì xoá, chỉ giữ điểm của nó trong `experiments/scores/all.txt`.

## Code

- Python 3.12. Thư viện ở `trat/`, lệnh ở `scripts/`, chạy từ thư mục gốc bằng `python -m scripts.<tên>`.
- Script không import script khác; phần dùng chung đưa vào `trat/`.
- Web: TypeScript strict, `npm run build` phải qua.
