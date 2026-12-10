# 0004: Thêm Lightning AI, cất checkpoint trên Hugging Face

Ngày 10/12/2026, issue #33 và #36. Thay phần "nơi train" và "checkpoint" của [0003](0003-free-gpu-platforms.md); các luật
khác của 0003 giữ nguyên.

## Bối cảnh

Kaggle cho khoảng 30 giờ GPU mỗi tuần, còn Colab không công bố hạn mức, nên chỉ hai nơi này thì có tuần không đủ giờ
GPU. Chủ repo muốn dùng thêm các nền tảng có GPU miễn phí khác và muốn train bị cắt ở đâu thì chạy tiếp được từ chỗ đó.
Theo 0003, checkpoint nằm trên Google Drive (Colab) hay output của phiên trước (Kaggle), nên không chuyển được từ nền
tảng này sang nền tảng khác.

Ngày 10/12/2026 các nền tảng khác được thử như sau:

- Lightning AI: gói Free không cần thẻ, cần số điện thoại; trang giá ghi gói Free dùng được GPU T4, L4, L40S và có 50 GB
  lưu trữ, nhưng không ghi số giờ GPU miễn phí mỗi tháng ([pricing](https://lightning.ai/pricing)). Đăng ký được.
- Paperspace: không đăng ký được, vì không gửi được mã xác minh SMS tới số Việt Nam.
- Google Cloud: tài khoản dùng thử không được cấp GPU nếu chưa nâng lên tài khoản trả phí
  ([Free Trial](https://docs.cloud.google.com/free/docs/free-cloud-features)). Lượt đăng ký bị Google từ chối (mã
  OR_BACR2_59), đang chờ Google xem xét lại.
- Modal và SageMaker Studio Lab chưa thử: trang giá của Modal không nói có cần thẻ không, trang FAQ của Studio Lab không
  đọc được.

## Quyết định

- Train và sinh dữ liệu chạy ở nơi đang có GPU rảnh: Kaggle, Colab, Lightning AI hay laptop. Google Cloud được thêm vào
  khi Google mở tài khoản.
- Checkpoint được cất trong một repo private trên Hugging Face. Script train lưu checkpoint sau mỗi N bước và khi sắp hết
  giờ phiên, đẩy lên repo đó; lần chạy sau, ở nền tảng nào cũng vậy, tải bản mới nhất về rồi chạy tiếp từ bước đã lưu.
  Phần dùng chung nằm ở `trat/checkpoint.py`.
- Repo checkpoint chỉ chứa weights, trạng thái optimizer và dữ liệu train lấy từ nguồn công khai, theo luật dữ liệu của
  0003.

## Hệ quả

- Một lượt train có thể bắt đầu ở Kaggle rồi chạy nốt ở Lightning AI hay Colab.
- Cần token Hugging Face có quyền ghi trên mọi nền tảng train; token nằm trong secret của nền tảng hay
  `~/.cache/huggingface/token`, không nằm trong repo hay dataset.
- Repo private trên Hugging Face có giới hạn dung lượng, nên chỉ giữ checkpoint mới nhất, không giữ lịch sử từng bước.
