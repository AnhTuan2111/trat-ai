# Còn bao nhiêu tác vụ, model nào cho từng tác vụ

Ghi ngày 28/11/2026. Mười tác vụ lấy từ bảng ở [../vision.md](../vision.md). Cột Đã có là điều đo được trong repo;
cột Model ứng viên là điều đọc được từ model card và bài báo, chưa chạy thử trên dữ liệu của Trát.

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

## Làm gì trước

Trích thông tin và phân loại có dữ liệu ngay: mỗi văn bản trên vanban.chinhphu.vn đã có đáp án do cơ quan nhập. Phần
số ký hiệu, ngày, cơ quan ban hành làm bằng luật trên dòng OCR được, đo được ngay trên đáp án đó; phần còn lại mới cần
PhoBERT. Ba tác vụ dùng embedding cần dữ liệu của hệ thống thật, trừ văn bản liên quan. Ba tác vụ cần language model
nên để sau cùng, sau khi đo được tốc độ trên CPU.
