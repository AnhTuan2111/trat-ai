<p align="center">
  <img src="../web/public/favicon.svg" width="96" alt="Logo Trát: con dấu son, chữ 劄">
</p>

<h1 align="center">Trát</h1>

<p align="center">Đọc văn bản hành chính tiếng Việt bằng AI, chạy trên CPU, không gọi ra ngoài.</p>

Văn bản hành chính đến tay văn thư thường là bản scan, ảnh chụp hay PDF đã ký số, và văn thư phải gõ lại số ký hiệu,
ngày ban hành, trích yếu, người ký vào hệ thống quản lý văn bản. Trát đọc những văn bản đó rồi trả các trường ấy để hệ
thống điền sẵn. Mọi model chạy trên máy chủ cài Trát, nên văn bản không phải gửi ra ngoài.

Chữ *trát* (劄) là từ Hán Việt, thời xưa dùng để chỉ văn bản hành chính. Logo là con dấu son khắc chữ ấy.

<img src="assets/playground.png" alt="Trang Chạy thử: một quyết định lấy từ vanban.chinhphu.vn, bên phải là số ký hiệu, ngày, loại văn bản, trích yếu, người ký, chức vụ, cơ quan ban hành mà trat-extract đọc được, kèm độ tin cậy">

## Làm được gì

Trát là một provider nói chuẩn API của OpenAI. Hệ thống quản lý văn bản thêm Trát như thêm một nhà cung cấp model, rồi
gọi `/v1/chat/completions` với một trong sáu model dưới đây, không phải sửa code:

| Model | Trả về gì | Làm bằng gì |
|---|---|---|
| `trat-ocr` | chữ cả trang của bản scan, ảnh chụp | PP-OCRv6 tìm dòng chữ, VietOCR đọc từng dòng |
| `trat-extract` | số ký hiệu, ngày ban hành, trích yếu, người ký, chức vụ người ký, cơ quan ban hành, cơ quan chủ quản, loại văn bản, độ khẩn, độ mật | BamiBERT fine-tune; cơ quan, chức vụ, độ khẩn, độ mật đọc theo luật |
| `trat-classify` | loại văn bản, lĩnh vực, độ khẩn, độ mật của văn bản đi | phần phân loại của `trat-extract`; lĩnh vực chọn trong danh sách của cơ quan bằng e5-small fine-tune |
| `trat-sign-layout` | ô số, ô ngày, chỗ ký, chỗ đóng dấu, chỗ ký nháy, phụ lục trên văn bản sắp ký; chỗ ghi số, ngày ban hành | model tìm vùng ký (ConvNeXt-Tiny, đầu DETR) cộng luật bố cục theo Nghị định 30/2020/NĐ-CP |
| `trat-form` | các trường của biểu mẫu, theo khuôn JSON client gửi | Gemma 4 E2B chạy bằng llama.cpp, grammar dựng từ khuôn |
| `trat-chat` | câu trả lời, hay lời gọi công cụ của client | Gemma 4 E2B chạy bằng llama.cpp |

VietOCR và BamiBERT được train thêm trên văn bản tải từ [vanban.chinhphu.vn](https://vanban.chinhphu.vn), vì trang này
ghi sẵn số ký hiệu, ngày, người ký của từng văn bản nên có đáp án để học và để chấm; VietOCR còn học thêm chữ viết tay.
Bản đang chạy và điểm của từng model trên golden dataset ghi ở bảng của [docs/vision.md](../docs/vision.md), cách đo ghi
ở [docs/research/](../docs/research/README.md).

Trát có thêm trang web gồm bốn trang: Chạy thử (chạy bốn model đầu bảng trên tệp thật), Model (phiên bản đang
chạy, lịch sử phát hành và điểm của từng bản), API key và Docs (cách kết nối, request và response của từng model).

Trát chưa làm các tác vụ tóm tắt, soạn thảo, chuyển xử lý, văn bản liên quan, hiểu câu hỏi tra cứu, thời hạn lưu trữ. Kế
hoạch ở [docs/vision.md](../docs/vision.md).

## Chạy thử

Các bước cài và chạy trên Windows ghi ở [README.md](../README.md).

## Đọc thêm

- [ARCHITECTURE.md](../ARCHITECTURE.md): code chia thế nào, một văn bản đi qua những bước nào.
- [docs/research/](../docs/research/README.md): đã đo và đã tìm hiểu gì, kèm nguồn.
- [docs/decisions/](../docs/decisions/README.md): vì sao chọn cách này.
