# Còn bao nhiêu tác vụ, model nào cho từng tác vụ

Ghi ngày 28/11/2026, nên phần Đếm và cột Đã có là tình trạng ngày ấy; tình trạng mới nhất ở bảng của
[../vision.md](../vision.md). Mười tác vụ lấy từ bảng ở [../vision.md](../vision.md). Cột Đã có là điều đo được trong
repo; cột Model ứng viên là điều đọc được từ model card và bài báo, chưa chạy thử trên dữ liệu của Trát.

## Đếm

Trát mới làm xong 1 trên 10 tác vụ (OCR trang). Tác vụ vị trí ký, đóng dấu làm được một phần: dòng số, dòng ngày,
khung con dấu; còn thiếu khối chữ ký, dấu kết thúc "./.", dòng "Nơi nhận", phụ lục. Tám tác vụ còn lại chưa làm.

## Từng tác vụ

| Tác vụ | Đã có | Cách làm và model ứng viên | Dữ liệu để train và đo |
|---|---|---|---|
| OCR trang | PP-OCRv6 det và VietOCR fine-tune | train tiếp VietOCR của Trát | dòng thật cắt từ PDF có lớp text (`datasets/gov`, `experiments/data`) |
| Vị trí ký, đóng dấu | dòng số, dòng ngày, khung con dấu | thêm luật bố cục theo Nghị định 30 cho khối chữ ký, "./.", "Nơi nhận"; `PP-DocLayout-M` đang dùng tìm con dấu | PDF có lớp text cho đáp án vị trí chữ; bản scan thật cần người đánh dấu |
| Trích thông tin | chưa | luật bố cục trên dòng OCR cho số ký hiệu, ngày, cơ quan ban hành; PhoBERT gắn nhãn token cho trích yếu, người ký | trang văn bản trên vanban.chinhphu.vn ghi sẵn số ký hiệu, ngày ban hành, loại văn bản, cơ quan ban hành, người ký, trích yếu kèm PDF |
| Phân loại | chưa | PhoBERT phân loại câu trên trích yếu và phần đầu văn bản | loại văn bản và cơ quan ban hành lấy từ cùng trang trên; lĩnh vực, độ khẩn, độ mật chưa có nguồn |
| Thời hạn lưu trữ | chưa | so embedding giữa văn bản và từng mục của bảng thời hạn lưu trữ | cần bảng thời hạn lưu trữ và vài trăm văn bản đã gán mục |
| Gợi ý nơi xử lý | chưa | so embedding, xếp hạng danh sách đơn vị ứng viên | cần lịch sử văn bản đến và đơn vị đã xử lý, chỉ hệ thống thật mới có |
| Văn bản liên quan | chưa | so embedding giữa các văn bản, cộng với số hiệu văn bản được nhắc trong nội dung | câu "sửa đổi, bổ sung Nghị định số..." trong trích yếu cho sẵn cặp văn bản liên quan |
| Hiểu câu hỏi tra cứu | chưa | luật cho số hiệu, ngày, loại văn bản; language model nhỏ cho phần còn lại | cần câu hỏi thật của người dùng |
| Tóm tắt | chưa | language model nhỏ chạy CPU | trích yếu trên vanban.chinhphu.vn là bản tóm một câu, dùng đo được |
| Gợi ý soạn thảo | chưa | language model nhỏ chạy CPU, cho thêm mẫu thể thức theo Nghị định 30 | văn bản thật cùng loại làm mẫu |

## Model ứng viên

- **Embedding tiếng Việt** cho thời hạn lưu trữ, nơi xử lý, văn bản liên quan. VN-MTEB có 41 tập dữ liệu thuộc sáu
  loại tác vụ, so cả multilingual-e5, bge-m3 và vietnamese-bi-encoder của BKAI
  ([VN-MTEB](https://arxiv.org/abs/2507.21500)). Model card của AITeamVN/Vietnamese_Embedding, bản fine-tune từ
  bge-m3, ghi điểm của nó cao hơn bge-m3 và cao hơn vietnamese-bi-encoder trên bảng của chính card đó
  ([model card](https://huggingface.co/AITeamVN/Vietnamese_Embedding)); đó là số của tác giả, chưa ai kiểm tra lại.
  Việc cần làm: chọn hai ba model, đo trên cặp văn bản liên quan lấy từ trích yếu.
- **PhoBERT** cho trích thông tin và phân loại. PhoBERT cần câu đã tách từ bằng RDRSegmenter của VnCoreNLP. Giấy
  phép không thống nhất: card của `phobert-base-v2` ghi AGPL-3.0, còn card của hai bản base và large ghi MIT
  ([phobert-base-v2](https://huggingface.co/vinai/phobert-base-v2), [phobert-base](https://huggingface.co/vinai/phobert-base)).
  Phải hỏi ý kiến về giấy phép trước khi đưa vào sản phẩm; tạm thời dùng `phobert-base` (MIT) để thử.
- **Language model nhỏ** cho tóm tắt, soạn thảo, câu hỏi tra cứu. Chưa tìm thấy bài đo nào so Qwen3, Gemma 3 trên
  tóm tắt tiếng Việt chạy CPU. Có một adapter LoRA trên Qwen3-1.7B cho tóm tắt hội thoại tiếng Việt, ROUGE-1 F1 0,47
  trên tập test của tác giả ([model card](https://huggingface.co/hongduc05/qwen3-chat-sum-4)); một bài tháng 4/2026
  dùng Qwen3-1.7B cho bài toán tiếng Việt ([arXiv 2604.17794](https://arxiv.org/abs/2604.17794)). Việc cần làm: tự
  đo vài model 1-4B qua llama.cpp trên CPU của máy chủ, chấm trên trích yếu, ghi số token mỗi giây.

## BamiBERT

Đọc ngày 28/11/2026 từ model card, `config.json` và bài báo
([model card](https://huggingface.co/Qualcomm-AI-Research/BamiBERT), [arXiv 2607.02259](https://arxiv.org/abs/2607.02259)).

- Cùng nhóm tác giả với PhoBERT, ra tháng 7/2026. Kiến trúc RoBERTa cỡ base: 12 lớp, hidden 768, vocab 20.481 token,
  tệp weights 412 MB ở float32, tính ra khoảng 103 triệu tham số (PhoBERT-base 135 triệu, phần lớn chênh do vocab lớn hơn).
- Đọc tối đa 2.048 token, PhoBERT 256 token. Nhận chữ thô, không cần tách từ bằng RDRSegmenter của VnCoreNLP (công cụ
  này chạy bằng Java).
- Train sẵn trên 129 GB chữ tiếng Việt, 20 epoch, dữ liệu tới tháng 12/2022. Model card ghi có thể lệch về tiếng miền
  Bắc.
- Bài báo so trên 8 bộ dữ liệu, chỉ với các model cỡ base, không có PhoBERT-base-v2 hay PhoBERT-large. Nhận dạng thực
  thể (PhoNER_COVID19) F1 94,90 so với 94,20 của PhoBERT-base; suy luận câu (ViNLI) accuracy 81,01 so với 78,00; phân
  loại chủ đề (UIT-VSFC Topic) 89,34 so với 89,24. Sáu bộ còn lại là bình luận mạng xã hội. Không có bộ nào là văn bản
  hành chính hay pháp luật, không có số đo tốc độ.
- Model card ghi `transformers<=5.5.0`.

Giấy phép gồm BSD 3-Clause Clear và Responsible AI License của Qualcomm
([RAIL](https://www.qualcomm.com/site/responsible-ai-license), bản 17/2/2026). Model card ghi model dành cho nghiên cứu và
giáo dục. RAIL không cấm dùng thương mại, nhưng:

- cấm hai mươi nhóm việc, trong đó có dùng cho quân đội, kể cả dự án do tổ chức quân đội tài trợ hay đặt hàng, và ra
  quyết định hoàn toàn tự động ảnh hưởng tới quyền lợi pháp lý của một người;
- xếp vào nhóm rủi ro cao các việc liên quan tới dịch vụ công thiết yếu, quản lý tư pháp và quá trình dân chủ; Qualcomm
  khuyên không dùng, ai dùng thì tự chịu rủi ro và phải bồi thường cho Qualcomm nếu có kiện tụng;
- Qualcomm giữ quyền theo dõi việc dùng, điều này chỉ áp vào dịch vụ trên mạng của Qualcomm, không áp vào bản chạy
  không mạng.

Trát chỉ gợi ý (mỗi trường có độ tin cậy), người dùng mới quyết định. Khách hàng là cơ quan nhà nước, có thể có cơ quan
thuộc quân đội, nên trước khi đưa BamiBERT vào sản phẩm phải để công ty quyết.

## Làm gì trước

Trích thông tin và phân loại có dữ liệu ngay: mỗi văn bản trên vanban.chinhphu.vn đã có đáp án do cơ quan nhập. Phần
số ký hiệu, ngày, cơ quan ban hành làm bằng luật trên dòng OCR được, đo được ngay trên đáp án đó; phần còn lại mới cần
PhoBERT. Ba tác vụ dùng embedding cần dữ liệu của hệ thống thật, trừ văn bản liên quan. Ba tác vụ cần language model
nên để sau cùng, sau khi đo được tốc độ trên CPU.
