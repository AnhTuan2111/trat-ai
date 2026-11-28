# Tầm nhìn

## Mục tiêu

Trát là dịch vụ AI đọc văn bản cho một hệ thống quản lý văn bản dùng ở cơ quan nhà nước Việt Nam. Dịch vụ chạy trên máy
chủ của khách hàng, bằng CPU, không cần mạng. Nó đọc văn bản hành chính (bản scan, ảnh chụp, PDF đã ký số) rồi trả lời
các tác vụ AI mà hệ thống đó gửi sang. Model được fine-tune trên máy có GPU, rồi mang sang máy chủ dưới dạng tệp.

Khách hàng đòi deploy on-premise, nên lúc chạy không được gọi model nào trên cloud.

## Các tác vụ cần phục vụ

Hệ thống quản lý văn bản đã định nghĩa sẵn mười tác vụ AI, mỗi tác vụ trả về một khuôn JSON cố định. Hiện hệ thống trả
lời cả mười bằng một language model thuê ngoài; Trát được làm ra để trả lời chúng ngay trên máy chủ của khách. Bảng
ghép từng tác vụ với mã và khuôn JSON của hệ thống được giữ ngoài repo.

| Tác vụ | Hệ thống cần nhận lại | Cách dựng có thể dùng (cần tìm hiểu thêm) | Tình trạng |
|---|---|---|---|
| OCR trang | chữ của từng trang, chất lượng trang | text detection và đọc dòng chữ tiếng Việt | chạy được: PP-OCRv6 det và VietOCR, CER (tỉ lệ ký tự đọc sai) 0,08% với model `mix1500lr3` trên dòng thật cắt từ PDF, xem [research](research/README.md) |
| Vị trí ký, đóng dấu | dòng số, dòng ngày, khối chữ ký, dấu kết thúc "./.", dòng "Nơi nhận", phụ lục; trên trang scan thì khung chỗ số, ngày, chữ ký, con dấu | luật bố cục theo Nghị định 30/2020/NĐ-CP trên các dòng OCR, tìm con dấu | một phần: dòng số, dòng ngày, khung con dấu |
| Trích thông tin | cơ quan ban hành, cơ quan chủ quản, số ký hiệu, ngày, loại văn bản, trích yếu, người ký, độ khẩn, độ mật | luật bố cục trên các dòng OCR, token classifier nhỏ | chưa làm |
| Phân loại | loại văn bản, lĩnh vực, độ khẩn, độ mật, trích yếu | text classifier | chưa làm |
| Thời hạn lưu trữ | một mục trong bảng thời hạn lưu trữ | text classifier hoặc so embedding | chưa làm |
| Gợi ý nơi xử lý | đơn vị xử lý, chọn trong danh sách ứng viên cho sẵn | so độ giống embedding, xếp hạng | chưa làm |
| Văn bản liên quan | văn bản liên quan và kiểu liên quan, chọn trong danh sách ứng viên | so độ giống embedding, xếp hạng | chưa làm |
| Hiểu câu hỏi tra cứu | bộ lọc và từ khoá rút ra từ câu hỏi tự nhiên | luật, language model nhỏ | chưa làm |
| Tóm tắt | tóm tắt 2-3 câu, ý chính, việc cần làm kèm thời hạn | language model nhỏ chạy CPU | chưa làm |
| Gợi ý soạn thảo | dàn ý và phần thân của văn bản đi | language model nhỏ chạy CPU | chưa làm |

Chatbot có gọi tool thì để sau, khi các tác vụ trên đã chạy được.

## Hướng đi: một dịch vụ, bên trong nhiều model nhỏ

Chốt ngày 27/11/2026. Hệ thống làm được cả mười tác vụ bằng một model vì nó gọi một language model lớn thuê ngoài; model
cỡ đó cần cụm GPU, không đem về chạy CPU on-premise được. Một model nhỏ làm hết mười tác vụ có lẽ chạy chậm trên CPU và
đọc chữ Việt trên bản scan kém hơn pipeline OCR (chưa đo); nó sai ở đâu cũng khó tách ra để đo.

Vì thế Trát là một dịch vụ: nhìn từ phía hệ thống, nó là một nơi trả lời đủ mười tác vụ theo khuôn JSON. Bên trong, mỗi
tác vụ dùng thứ rẻ nhất làm được việc:

- OCR là nền: phần lớn các tác vụ trong bảng trên cần chữ của văn bản, và chữ đó do OCR lấy ra.
- Vị trí ký, đóng dấu và trích thông tin dùng luật bố cục theo Nghị định 30 trên kết quả OCR; chỗ luật không làm được
  mới thêm model nhỏ.
- Phân loại, thời hạn lưu trữ, nơi xử lý, văn bản liên quan dùng text classifier hay so embedding.
- Chỉ tóm tắt, gợi ý soạn thảo và hiểu câu hỏi tra cứu cần language model nhỏ.

Phần làm mỗi tác vụ có tập test riêng để đo, phần nào kém thì thay riêng phần đó. Thứ tự làm:

1. OCR và vị trí ký, đóng dấu; cần bản scan thật có đáp án.
2. Trích thông tin, rồi phân loại.
3. Thời hạn lưu trữ, nơi xử lý, văn bản liên quan.
4. Tóm tắt, gợi ý soạn thảo, hiểu câu hỏi tra cứu, sau khi đo được language model nhỏ nào chạy nổi trên CPU.
5. Cho hệ thống gọi được Trát theo khuôn JSON của nó (cách gọi còn mở, xem Câu hỏi còn mở), để hệ thống chuyển từng
   tác vụ sang Trát khi tác vụ đó đủ tốt.

### Provider và model

Chốt ngày 28/11/2026. Với hệ thống, Trát là một nhà cung cấp model (provider) nói chuẩn API của OpenAI, giống các nhà
cung cấp model thuê ngoài mà hệ thống đang dùng. Mỗi tác vụ là một model của provider đó, tên bắt đầu bằng `trat-`:
`trat-ocr`, `trat-sign-layout`, `trat-extract`, `trat-classify`... Bên trong, mỗi model là một pipeline riêng hợp với
tác vụ của nó (OCR, luật bố cục, BamiBERT, sau này có thể là language model nhỏ). Hệ thống chọn model `trat-*` cho tác
vụ nào đã đủ tốt, tác vụ khác vẫn dùng model thuê ngoài. Thiết kế endpoint ở issue #8.

Trát chạy trên máy chủ nội bộ, hệ thống gọi tới qua mạng. Lúc trả lời, Trát không gọi ra dịch vụ hay model nào bên
ngoài. Khi khách muốn tự chạy Trát trên máy chủ của họ thì cấu hình lại.

## Nguyên tắc

- Lúc chạy: không mạng, chỉ CPU. GPU chỉ dùng để train.
- Model mới chỉ thay model cũ khi đã đo trên cùng một tập test cố định, chia theo văn bản.
- Chỗ nào thể thức văn bản đã do luật quy định thì dùng luật trước; model chỉ dùng ở chỗ luật không làm được.
- Trả lời theo khuôn JSON của hệ thống, để hệ thống chuyển một tác vụ từ model thuê ngoài sang Trát mà không phải sửa
  code của nó.

## Câu hỏi còn mở

- Language model nhỏ nào, nếu có, làm được tóm tắt, gợi ý soạn thảo và hiểu câu hỏi tra cứu trên CPU đủ nhanh.
- Lấy bản scan thật có đáp án ở đâu, với nhiều biến thể (thiếu chữ ngày, giấy bẩn, mờ, viết tay).
