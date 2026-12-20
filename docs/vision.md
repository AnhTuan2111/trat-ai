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

| Tác vụ | Hệ thống cần nhận lại | Cách dựng có thể dùng (cần tìm hiểu thêm) | Tình trạng ngày 19/12/2026 |
|---|---|---|---|
| OCR trang | chữ của từng trang, chất lượng trang | text detection và đọc dòng chữ tiếng Việt | chạy được, `trat-ocr` v8: nắn trang chụp nghiêng, chụm phối cảnh về phẳng, PP-OCRv6 det tìm dòng, PP-LCNet đoán chiều dòng, VietOCR train thêm trên ảnh web xấu đọc dòng; golden dòng cắt sẵn 436/476 dòng đúng trọn, sai 0,28% ký tự; golden ảnh cả trang 61 trang 1.039/1.565 dòng, sai 4,72% ký tự (issue #61). Chất lượng trang mới chỉ báo trang trống hay không |
| Vị trí ký, đóng dấu | dòng số, dòng ngày, khối chữ ký, dấu kết thúc "./.", dòng "Nơi nhận", phụ lục; trên trang scan thì khung chỗ số, ngày, chữ ký, con dấu | luật bố cục theo Nghị định 30/2020/NĐ-CP trên các dòng OCR, tìm con dấu | chạy được, `trat-sign-layout` v6: luật bố cục cộng model tìm vùng ký (chữ ký, con dấu, ô số, ô ngày, dòng Kèm theo), bộ chấm dòng cho ký nháy, và chỗ ghi số, ngày; golden dataset 114/128 văn bản đặt đúng chữ ký (issue #56) |
| Trích thông tin | cơ quan ban hành, cơ quan chủ quản, số ký hiệu, ngày, loại văn bản, trích yếu, người ký, độ khẩn, độ mật | luật bố cục trên các dòng OCR, token classifier nhỏ | chạy được, `trat-extract` v5: BamiBERT cộng luật; golden dataset, đo như hệ thống gửi chữ (lớp text mọi trang hay OCR 20 trang đầu, rồi phần đầu cộng đoạn quanh khối ký): số ký hiệu 101/110, ngày 104/110, trích yếu 79/110, người ký 91/110, chức vụ thật của người ký 71/110 văn bản (`experiments/scores/extract_scores_v5_qlvb.json`, issue #66) |
| Phân loại | loại văn bản, lĩnh vực, độ khẩn, độ mật, trích yếu | text classifier | chạy được, `trat-classify` v6: loại văn bản bằng BamiBERT, lĩnh vực bằng e5-small, độ khẩn, độ mật theo luật; chưa gợi ý trích yếu; golden dataset loại văn bản 85/110 khi chỉ có trích yếu (`experiments/scores/classify_scores_v6.json`) |
| Thời hạn lưu trữ | một mục trong bảng thời hạn lưu trữ | text classifier hoặc so embedding | ngày 20/12/2026 có `trat-retention` trong provider nhưng chưa deploy: cross-encoder của trat-related cộng điểm trùng từ, không đủ gần thì chọn mục chung theo hình thức; bảng 321 mục của Văn bản hợp nhất 88/2026/VBHN-NHNN, 90 văn bản gắn tay, gửi 80 mục đầu như hệ thống: 45 văn bản của Chính phủ chọn mục chấp nhận được 45/45, 45 văn bản của Ngân hàng Nhà nước 27/45 (mục đúng nằm sau vị trí 80 ở 12 văn bản) (`experiments/scores/retention_scores_v1.json`, issue #65) |
| Gợi ý nơi xử lý | đơn vị xử lý, chọn trong danh sách ứng viên cho sẵn | so độ giống embedding, xếp hạng | ngày 22/12/2026 có `trat-route` trong provider nhưng chưa deploy: bi-encoder multilingual-e5-base fine-tune trên 908 công văn gắn tay bộ chủ trì; test 334 công văn, bộ chủ trì đứng đầu 214, nằm trong ba gợi ý 284; bộ 12 phòng của một ngân hàng mẫu (model chưa thấy lúc train, 61 văn bản test) đứng đầu 41/61, trong ba gợi ý 51/61; 0,06 giây mỗi văn bản trên CPU laptop (`experiments/scores/route_train_report_v1.json`, `route_scores_v2_test.json`, issue #64) |
| Văn bản liên quan | văn bản liên quan và kiểu liên quan, chọn trong danh sách ứng viên | so độ giống embedding, xếp hạng | ngày 20/12/2026 có `trat-related` trong provider nhưng chưa phát hành: cross-encoder bge-reranker-v2-m3 train trên 160 văn bản gắn tay; bộ test 60 văn bản, 670 cặp gắn tay: AP 0,943, gợi ý đúng 62/74, bắt được 62/94 cặp liên quan (`experiments/scores/related_scores_v1.json`, issue #62) |
| Hiểu câu hỏi tra cứu | bộ lọc và từ khoá rút ra từ câu hỏi tự nhiên | luật, language model nhỏ | ngày 20/12/2026 có `trat-search` trong provider nhưng chưa deploy: luật, không dùng model học máy; câu hỏi viết tay, lần chấm đầu đúng trọn 54/60 câu bộ test và 39/40 câu bộ test thứ hai (issue #63) |
| Tóm tắt | tóm tắt 2-3 câu, ý chính, việc cần làm kèm thời hạn | language model nhỏ chạy CPU | ngày 20/12/2026 có `trat-summary` trong provider nhưng chưa deploy: việc và thời hạn tách bằng luật, Gemma 4 E2B viết nội dung chính và ý chính; 28 văn bản của Văn phòng Chính phủ gắn tay: thời hạn đúng 28, sai 0, sót 1; Gemma viết 150-220 token, ước 20-30 giây trên cụm (`experiments/scores/summary_scores_v1_test.json`, `summary_scores_v1_gold.json`, issue #65) |
| Gợi ý soạn thảo | dàn ý và phần thân của văn bản đi | language model nhỏ chạy CPU | ngày 20/12/2026 có `trat-draft` trong provider nhưng chưa deploy: Gemma 4 E2B học cách viết từ văn bản tham khảo; tám ca tự viết ý chính, đọc bằng mắt 7/8 bản nháp dùng được, viết 190-400 token, ước tối đa 44 giây trên cụm (`experiments/scores/draft_scores_v1.json`, issue #65) |

Ngoài mười tác vụ trên, Trát có thêm hai model dùng Gemma 4 E2B chạy bằng llama.cpp trên CPU. `trat-form` v1 điền trường
biểu mẫu theo khuôn client gửi (issue #58), còn `trat-chat` v1 trả lời câu hỏi và gọi công cụ của client (issue #59); cả
hai phát hành ngày 18/12/2026. Phiên bản ghi trong bảng và đoạn này là bản chạy trên máy chủ ngày 18/12/2026; bản đang
chạy lúc khác xem ở trang Model của web hay bằng `python -m scripts.live_models --kube trat`.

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
5. Cho hệ thống gọi được Trát theo khuôn JSON của nó (cách gọi chốt ở mục Provider và model dưới đây), để hệ thống
   chuyển từng tác vụ sang Trát khi tác vụ đó đủ tốt.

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

- Gemma 4 E2B đã chạy trên CPU cho `trat-form` và `trat-chat`. Còn mở: nó, hay language model nhỏ nào khác, làm được
  tóm tắt, gợi ý soạn thảo và hiểu câu hỏi tra cứu đủ tốt và đủ nhanh hay không.
- Lấy bản scan thật có đáp án ở đâu, với nhiều biến thể (thiếu chữ ngày, giấy bẩn, mờ, viết tay).
