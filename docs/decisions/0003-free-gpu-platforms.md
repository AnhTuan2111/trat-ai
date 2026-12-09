# 0003: Train trên laptop, Google Colab và Kaggle

Ngày 09/12/2026, issue #33. Thay phần "train chạy ở máy train" của [0002](0002-web-for-users.md); phần web của 0002 giữ
nguyên.

## Bối cảnh

Máy train duy nhất là một laptop có RTX 4050 6 GB VRAM và 15 GB RAM. Pipeline train chạy nền trên laptop từng bị tắt vì
thiếu RAM, và máy từng sập giữa lúc train dòng tên người ký (#28). Thuê GPU theo giờ thì tốn tiền mà chưa có kinh phí.
Google Colab bản miễn phí cho GPU T4 16 GB VRAM, Kaggle cho khoảng 30 giờ GPU mỗi tuần. Cả hai không tốn tiền, nhưng cắt
phiên sau 9-12 tiếng và không đảm bảo lúc nào cũng có GPU
([Colab FAQ](https://research.google.com/colaboratory/faq.html), [Kaggle GPU](https://www.kaggle.com/page/GPU-tips-and-tricks)).

## Quyết định

- Train chạy ở nơi đang có GPU rảnh: laptop, Colab bản miễn phí hay Kaggle. Cùng một lệnh trong `scripts/` chạy được ở
  cả ba nơi.
- Script train lưu checkpoint định kỳ và chạy tiếp được từ checkpoint (#33), vì Colab và Kaggle cắt phiên.
- Chỉ đưa dữ liệu lấy từ nguồn công khai, như văn bản trên vanban.chinhphu.vn, lên Colab và Kaggle. Văn bản của khách
  hàng chỉ train trên máy của nhóm.
- Mỗi nền tảng dùng một tài khoản, vì FAQ của Colab cấm dùng nhiều tài khoản để lách hạn mức.
- Tệp mô tả cạnh model ghi nền tảng và tên GPU đã dùng để train.
- Chấm điểm và phát hành model vẫn làm như 0002.

## Hệ quả

- Không tốn tiền GPU, và Colab fine-tune được model cần nhiều hơn 6 GB VRAM.
- Trước mỗi lần train trên Colab hay Kaggle phải chép code và dữ liệu lên đó.
- Colab không cho biết còn bao nhiêu hạn mức, nên có lúc không lấy được GPU và phải chuyển sang nơi khác.
- Cùng một cấu hình train trên hai loại GPU có thể ra số hơi khác nhau, nên khi so hai model thì xem cả GPU đã dùng.
