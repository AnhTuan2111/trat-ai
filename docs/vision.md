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

| Tác vụ | Hệ thống cần nhận lại | Cách dựng có thể dùng (cần tìm hiểu thêm) | Tình trạng ngày 24/12/2026 |
|---|---|---|---|
| OCR trang | chữ của từng trang, chất lượng trang | text detection và đọc dòng chữ tiếng Việt | chạy được, `trat-ocr` v11: nắn trang chụp nghiêng, chụm phối cảnh về phẳng, PP-OCRv6 det tìm dòng, model nhỏ đọc lượt đầu, dòng nó không chắc thì VietOCR đọc lại; golden dòng cắt sẵn 438/476 dòng đúng trọn, sai 0,27% ký tự; golden ảnh cả trang 61 trang 1.138/1.565 dòng, sai 4,22% ký tự, v9 là 1.113 dòng, 4,27% trên cùng bộ nhãn; đo lại trên cụm ngày 25/12/2026 qua API được 1.140 dòng, sai 3,71% ký tự, kèm 399 dòng rác đọc từ vết bẩn và hình vẽ. Client nén lại ảnh thành JPEG trước khi gửi thì mất 46 dòng, còn 1.094, nên gửi nguyên tệp ảnh (`experiments/scores/ocr_scores_v11.json`, issue #61). Trên cụm một trang tờ khai scan mất 1-5 giây, trước ngày 24/12/2026 là 12-15 giây (issue #67). Chất lượng trang mới chỉ báo trang trống hay không |
| Vị trí ký, đóng dấu | dòng số, dòng ngày, khối chữ ký, dấu kết thúc "./.", dòng "Nơi nhận", phụ lục; trên trang scan thì khung chỗ số, ngày, chữ ký, con dấu | luật bố cục theo Nghị định 30/2020/NĐ-CP trên các dòng OCR, tìm con dấu | chạy được, `trat-sign-layout` v7: luật bố cục cộng model tìm vùng ký (chữ ký, con dấu, ô số, ô ngày, dòng Kèm theo), bộ chấm dòng cho ký nháy, và chỗ ghi số, ngày; golden dataset 115/128 văn bản đặt đúng chữ ký (issue #56), khung ô ngày 83/93; đo lại trên cụm ngày 26/12/2026 trên bộ 31 trang khung ký thì con dấu đúng trọn 23/23, IoU trung bình 0,822, còn chữ ký đúng 22, thừa 8, sót 8, IoU trung bình 0,609; điền ngày, tháng, năm, địa danh vào chỗ trống trên bản scan và ảnh đúng 40/47, 41/47, 39/47, 42/46 trang, bản v6 chưa học các ô này nên chỉ đúng 4-6 trang (`experiments/scores/slots_scores_v7.json`, issue #54) |
| Trích thông tin | cơ quan ban hành, cơ quan chủ quản, số ký hiệu, ngày, loại văn bản, trích yếu, người ký, độ khẩn, độ mật | luật bố cục trên các dòng OCR, token classifier nhỏ | chạy được, `trat-extract` v5: BamiBERT cộng luật; golden dataset 110 văn bản, chữ do `trat-ocr` v9 đọc, gửi như hệ thống gửi, đo trên cụm ngày 24/12/2026: số ký hiệu 100, ngày 103, loại văn bản 107, cơ quan ban hành 101, trích yếu 95, người ký 93, chức vụ 92, đúng cả bảy trường 60. Hai số cuối chấm theo cách nới: nhãn ghi cả "KT. CHỦ TỊCH PHÓ CHỦ TỊCH" mà model chỉ trả "PHÓ CHỦ TỊCH" vẫn tính đúng, như lời nhắc của hệ thống dặn. So nguyên khối thì chức vụ chỉ đúng 14 và cả bảy trường chỉ còn 10 (đo lại trên cụm 25/12/2026: 90 và 65 theo cách nới, 14 và 10 theo nguyên khối) (trước khi có luật đọc theo vị trí: trích yếu 87, người ký 90, chức vụ 78, cả bảy trường 43). 9 văn bản dài hơn 20 trang không có trang ký trong phần hệ thống gửi (`experiments/scores/extract_release_v5.json`, issue #66, #68). Từ khi BamiBERT chạy bằng ONNX Runtime, 16 văn bản gửi lần lượt trên cụm có trung vị khoảng 3 giây, lâu nhất 9,3 giây (trước đó trung vị 5,9), kết quả từng trường không đổi (issue #67) |
| Phân loại | loại văn bản, lĩnh vực, độ khẩn, độ mật, trích yếu | text classifier | chạy được, `trat-classify` v7 (25/12/2026): loại văn bản bằng BamiBERT, lĩnh vực bằng e5-small, độ khẩn, độ mật theo luật; chưa gợi ý trích yếu; golden dataset loại văn bản 106/110 khi gửi kèm dự thảo như hệ thống, 89/110 khi chỉ có trích yếu, v6 được 85/110 trên cùng bộ. Model đọc trích yếu train lại trên 9.522 văn bản công khai; 21 ca còn sai thì Công điện 6 ca và Chỉ thị 5 ca, phần lớn là model trả rỗng vì không đủ chắc (`experiments/scores/classify_release_v7.json`) |
| Thời hạn lưu trữ | một mục trong bảng thời hạn lưu trữ | text classifier hoặc so embedding | chạy được, `trat-retention` v1: cross-encoder của trat-related cộng điểm trùng từ, không đủ gần thì chọn mục chung theo hình thức; bảng 321 mục của Văn bản hợp nhất 88/2026/VBHN-NHNN, gửi 80 mục đầu như hệ thống; golden dataset 240 văn bản, đo trên cụm: văn bản của Ngân hàng Nhà nước 124/130, văn bản còn lại 109/110 (`experiments/scores/retention_release_v1.json`, issue #65, #68). Văn bản có mục đúng nằm sau vị trí 80 thì hệ thống không gửi mục ấy, nên tính theo mục chấp nhận được trong 80 mục đầu. Chỉ chấm 12 mục trùng từ cao nhất, trung vị 6 giây (issue #67) |
| Gợi ý nơi xử lý | đơn vị xử lý, chọn trong danh sách ứng viên cho sẵn | so độ giống embedding, xếp hạng | chạy được, `trat-route` v2: bi-encoder multilingual-e5-base fine-tune trên 908 công văn gắn tay bộ chủ trì và 442 văn bản gắn tay phòng chủ trì; golden dataset 107 văn bản với 12 phòng của một ngân hàng mẫu: phòng chủ trì đứng đầu 87, trong ba gợi ý 104 (v1: 72 và 84); 334 công văn với 17 bộ, cơ quan: đứng đầu 205, trong ba gợi ý 285 (v1: 214 và 284). Lúc train model đã gặp 12 phòng này qua văn bản khác, nên cơ quan có phòng khác có thể thấp hơn (`experiments/scores/route_train_report_v2.json`, issue #64) |
| Văn bản liên quan | văn bản liên quan và kiểu liên quan, chọn trong danh sách ứng viên | so độ giống embedding, xếp hạng | chạy được, `trat-related` v2: cross-encoder bge-reranker-v2-m3 train trên 160 văn bản gắn tay, cộng luật bỏ quyết định khen thưởng trùng trích yếu; golden dataset 60 văn bản đo trên cụm: gợi ý đúng 47/50 nếu bỏ qua 7 gợi ý rơi vào ứng viên chưa rõ liên quan hay không, 47/57 nếu tính chúng là sai; bắt được 47/62 cặp liên quan, im lặng đúng 27/29 văn bản không có văn bản liên quan; trung vị 4 giây cho 12 ứng viên (`experiments/scores/related_release_v2.json`, issue #62, #67) |
| Hiểu câu hỏi tra cứu | bộ lọc và từ khoá rút ra từ câu hỏi tự nhiên | luật, language model nhỏ | chạy được, `trat-search` v2: luật, không dùng model học máy; golden dataset 67 câu viết theo lối gõ thật, lần chấm đầu đúng trọn 62 câu, bộ để dành 36 câu đúng 34 (v1: 26/67); đo lại trên cụm 25/12/2026 thì cả hai bộ đều đúng trọn, 67/67 và 36/36, nhưng luật đã được sửa sau khi xem hai bộ ấy nên số này không đo được sức khái quát; dưới 0,3 giây mỗi câu (`experiments/scores/search_release_v2.json`, issue #63) |
| Tóm tắt | tóm tắt 2-3 câu, ý chính, việc cần làm kèm thời hạn | language model nhỏ chạy CPU | chạy được, `trat-summary` v2: việc và thời hạn tách bằng luật, Gemma 4 E2B viết nội dung chính và ý chính; golden dataset 34 văn bản đo trên cụm: đủ 22/22 thời hạn ghi rõ ngày, không sai cái nào; tính cả 19 thời hạn chỉ ghi tháng, quý, năm hay ngày diễn ra sự kiện thì bắt được 23/41, sót 18; đọc bằng mắt 12 bản, không bản nào sai ý; trung vị 26 giây mỗi văn bản (`experiments/scores/summary_release_v2.json`, issue #65) |
| Gợi ý soạn thảo | dàn ý và phần thân của văn bản đi | language model nhỏ chạy CPU | chạy được, `trat-draft` v2: tách ý chính người soạn đưa, Gemma 4 E2B viết mỗi ý một đoạn, đoạn lệch ý gốc thì dùng câu của người soạn; golden dataset 12 ca đọc bằng mắt: 11 bản dùng ngay, 1 bản sửa nhẹ (v1: 3 và 5), nhưng 21/34 đoạn giữ nguyên câu của người soạn; đo trên cụm 5-16 giây mỗi bản (`experiments/scores/draft_release_v2.json`, issue #65) |

Sáu tác vụ dựng đêm 24/12/2026 gồm tra cứu, nơi xử lý, văn bản liên quan, thời hạn lưu trữ, tóm tắt và soạn thảo.
Điểm của chúng phải đọc kèm một điều. Golden dataset dựng lúc 01:46 tới 02:16 đêm ấy, còn các commit sửa luật nằm sau
mốc đó, từ 02:20 tới 05:36. Luật được vá theo chính bộ đo nên điểm cao lên mà chưa chắc model khái quát tốt hơn; bộ để dành
`search_b` cũng đã bị nhìn trong lúc viết luật. Muốn biết sức khái quát thật thì phải dựng bộ đo mới từ văn bản chưa ai
đụng tới, gắn nhãn tay, rồi không sửa luật theo nó (issue #69).

Ngoài mười tác vụ trên, Trát có thêm hai model cho client điền biểu mẫu và trò chuyện.

- `trat-form` v2 (24/12/2026, issue #58) điền tờ khai hoạt động báo chí bằng multilingual-e5-small gắn nhãn từng trường, 0,3-2,6 giây mỗi tờ trên
  cụm. Golden dataset 12 tờ khai scan: 827/863 trường ở lần chấm đầu, 846/863 với chữ của `trat-ocr` v11 và các luật viết từ lỗi thấy trên bộ ấy. Hai số ấy dùng cách chấm cũ; `score_form.py` bản hiện tại chấm chặt hơn, phạt cả lúc model bịa giá trị cho trường tờ khai bỏ trống, và theo cách ấy thì bản đang chạy được 797/864 trên schema đủ trường, 728/792 trên schema QLPV đang dùng, còn bản đo ngày 18/12 được 738/864 (đo trên cụm 26/12/2026);
  v1 dùng Gemma đúng 780/864, 57-488 giây (`experiments/scores/form_release_v2.json`). Bản chụp hộ chiếu đính kèm hồ sơ thì đọc bằng luật,
  mới thử trên trang tự vẽ, chưa đo trên hộ chiếu thật. Biểu mẫu loại khác vẫn do Gemma 4 E2B chạy bằng llama.cpp điền theo khuôn client gửi.
- `trat-chat` v2 (24/12/2026, issue #59) trả lời câu hỏi và gọi công cụ của client bằng Gemma 4 E2B cộng adapter LoRA: golden dataset 70 câu, đo
  trên cụm đúng 65, trung vị 2,5 giây mỗi câu. Số ấy chỉ đạt khi pod `trat-llm` có nạp adapter LoRA: từ 23/12
  tới 26/12/2026 pod chạy không có adapter nên chỉ được 52/70, nạp lại thì về 65/70, vậy nghi ngờ thì hỏi
  `/lora-adapters` của pod ấy trước. v1 đúng 62, 46-97 giây mỗi câu (`experiments/scores/chat_release_v2.json`).

Phiên bản ghi trong bảng và danh sách này là bản chạy trên máy chủ ngày 24/12/2026; bản đang chạy lúc khác xem ở trang Model của web hay bằng
`python -m scripts.live_models --kube trat`.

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
