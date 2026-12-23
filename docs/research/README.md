# Ghi chép tìm hiểu

Đo trên laptop của tôi (RTX 4050 6 GB để train, CPU để chạy), 25-27/11/2026. Kết quả gốc nằm trong
`experiments/scores/all.txt` và `out/eval_base.log`. Tệp sau không có trong Git; nó là output của lệnh ở mục Chỗ điền
số và ngày.

Mười tác vụ của hệ thống, tác vụ nào đã làm và model ứng viên cho từng tác vụ: [models-for-tasks.md](models-for-tasks.md).
Gợi ý lĩnh vực theo danh sách của cơ quan (issue #17): [field-suggestion.md](field-suggestion.md).
Chatbot hỏi đáp trên kho văn bản, golden set và điểm của e5-small kèm Gemma 4 E2B (issue #35):
[rag-chatbot.md](rag-chatbot.md).
OCR chữ viết tay, nguồn dữ liệu và điểm của trat-ocr v6: [handwriting-ocr.md](handwriting-ocr.md).

## Đọc chữ trong dòng

- Character dictionary của phần recognition trong PP-OCRv5, PP-OCRv6 và latin PP-OCRv5 thiếu khoảng 90 chữ tiếng Việt
  có dấu. Vì thế fine-tune recognition của PaddleOCR bằng vài ảnh không sửa được lỗi mất dấu; phải thêm ký tự vào
  character dictionary trước. Trên trang mẫu: PP-OCRv6 medium CER 14,95%, latin PP-OCRv5 13,95%. Lab dùng VietOCR
  thay cho phần recognition của PaddleOCR.
- VietOCR 0.3.13 bỏ mọi batch không đủ ảnh (dataset nhỏ mất gần hết dòng). Nó cũng mở LMDB với `map_size` 1 TB, và trên
  Windows dung lượng ấy có thể bị cấp phát thật. `scripts/finetune.py` thay cả hai chỗ. VietOCR cần `numpy<2`. Nới
  `image_max_width` quá 512 không giúp gì; cấu hình transformer còn tệ hơn.
- CER trên ba tập test, chạy bằng `scripts/run_all.sh` (script này gọi `python -m scripts.score` cho từng model):

| Model | Train trên | real_test | real_test_scan | syn_test |
|---|---|---|---|---|
| base | không | 2,23% | 1,87% | 5,49% |
| finetuned_v1 | tự sinh | 1,05% | 1,30% | 0,41% |
| real1500 | dòng thật | 0,26% | 0,18% | 5,55% |
| mix1500 | dòng thật và tự sinh | 0,11% | 0,22% | 0,43% |
| mix3000 | dòng thật và tự sinh | 0,08% | 0,20% | 0,21% |
| mix1500lr3 | dòng thật và tự sinh | 0,08% | 0,17% | 0,21% |

  Tập `real_test` gồm 1214 dòng thật cắt từ PDF. `real_test_scan` gồm các dòng ấy cắt từ trang đã giả lập scan, không
  phải bản scan thật; bước giả lập nằm ở `trat/scan.py`. `syn_test` là 200 dòng tự sinh. Chỉ train trên dòng thật
  thì model quên kiểu chữ tự sinh (syn_test quay về 5,5%); trộn hai nguồn thì giữ được cả hai.

- 28/11/2026, bộ dòng thật thứ hai `datasets/gov`: 110 văn bản tải từ vanban.chinhphu.vn (link ở
  `pages/gov/sources.txt`), 48 văn bản có lớp text, chia theo cụm văn bản ở `pages/gov/split.txt`, cắt bằng
  `python -m scripts.pdf_lines pages/gov datasets/gov --test ... --val ...`. Một văn bản có lớp text hỏng đã bị bộ lọc
  bỏ (issue #7); tập test còn 954 dòng, 53.239 chữ. Train trên GPU worker, chấm bằng `scripts.score --device cuda:0`.

| Model | Train trên | real_test | real_test_scan | syn_test | gov_test | gov_test_scan |
|---|---|---|---|---|---|---|
| mix1500lr3 | `mix_train`, 1500 iter, lr 3e-4 | 0,08% | 0,17% | 0,21% | 0,07% (38 chữ) | 0,16% (83 chữ) |
| mix3000lr3 | `mix_train`, 3000 iter, lr 3e-4 | 0,09% | 0,20% | 0,13% | 0,08% (42 chữ) | 0,20% (107 chữ) |
| mixgov1500lr3 | `mix_train` và `gov_train`, 1500 iter, lr 3e-4 | 0,08% | 0,18% | 0,45% | 0,05% (28 chữ) | 0,15% (78 chữ) |

  Thêm dòng thật của văn bản mới giảm lỗi trên văn bản mới, giữ nguyên trên bộ cũ, nhưng đọc dòng tự sinh kém đi
  (`syn_test` từ 0,21% lên 0,45%). `mixgov1500lr3` thành model mặc định ngày 28/11/2026.

## Chỗ điền số và ngày

Chạy `python -m scripts.eval_fields pages/public` trên 21 PDF có lớp text, mỗi PDF thêm ba bản scan giả lập: dòng số
đạt 21/21 trên bản sạch và 62/63 trên bản scan; dòng ngày đạt 20/21 trên bản sạch và 53/63 trên bản scan. Mười lần trượt
đều lệch 10-20 mm, tức bắt nhầm sang dòng khác, phần lớn ở `p23`, `p26`, `p28`. OCR phần đầu trang trên CPU: trung vị
2,54 giây, lâu nhất 3,45 giây.

## Trích thông tin và phân loại

29/11/2026. Hai bản BamiBERT fine-tune trên `datasets/docs`: 2.221 văn bản tải từ vanban.chinhphu.vn bằng
`scripts.gov_docs`, đáp án là các trường cơ quan nhập trên trang chi tiết văn bản. Chữ lấy bằng `scripts.doc_text`, train
bằng `scripts.train_doc` trên GPU laptop. Chấm bằng lệnh ghi đầu `scripts/bench_doc.py`, kết quả ở
`experiments/scores/doc_bench.json`. Tập test chia theo văn bản, gồm 151 văn bản có lớp text và 335 bản OCR. v1 là lượt
train đầu (994 tệp chữ), v4 là lượt bốn (2.841 tệp chữ, chữ lấy kèm ô chữ ký).

Văn bản ký số không ghi số và ngày vào lớp text mà vào ô chữ ký (form widget) đặt đè lên chỗ trống; 2.050/2.221 PDF có ô
này ở trang đầu. pdfium chỉ vẽ ô chữ ký khi mở PDF bằng `pdf_text.open_pdf(path, forms=True)`. Hệ thống quản lý văn bản
đọc lớp text bằng PDFBox `PDFTextStripper`, không đọc ô chữ ký, nên cột "lớp text" dưới đây là chữ Trát nhận khi chạy
thật.

| Model | Chữ đầu vào | Số ký hiệu | Ngày | Trích yếu | Người ký | Loại văn bản |
|---|---|---|---|---|---|---|
| v1 | lớp text | 25% | 29% | 82% | 62% | 52% |
| v4 | lớp text | 27% | 29% | 99% | 76% | 99% |
| v1 | lớp text và OCR ô chữ ký | 73% | 78% | 78% | 61% | 52% |
| v4 | lớp text và OCR ô chữ ký | 78% | 78% | 98% | 76% | 100% |
| v1 | OCR cả trang, không vẽ ô chữ ký | 65% | 67% | 79% | 50% | 78% |
| v4 | OCR cả trang, có vẽ ô chữ ký | 83% | 87% | 86% | 56% | 99% |

v1 cũng tăng số ký hiệu và ngày khi chữ có ô chữ ký, nên phần tăng ở hai trường này đến từ chữ đầu vào; phần tăng ở trích
yếu, người ký, loại văn bản đến từ model. Vẽ ô chữ ký làm người ký trên bản OCR của v4 giảm từ 60% xuống 56% (chưa xem
từng ca).

Trên máy chủ deploy (CPU, 6 nhân, không có AVX2), đo bằng request theo khuôn của hệ thống quản lý văn bản: `trat-extract`
trung vị 13,5 giây, `trat-classify` 2,9 giây, `trat-sign-layout` 0,1 giây, `trat-ocr` 22 giây một trang.

## Tốc độ trên cụm

23/12/2026, gọi `/v1` ngay trong pod `trat` (Xeon E5-2680 v4), mỗi việc một tới bốn lần nên là số ước chừng (issue #67). Từ bản
`c2c89db`, pod nạp và chạy thử model trước khi nhận request (127 giây), nên trang OCR đầu tiên mất 15,5 giây thay vì 58:

| Việc | Giới hạn 6 CPU, mã cũ | Giới hạn 12 CPU, mã cũ | Giới hạn 12 CPU, mã mới |
|---|---|---|---|
| OCR một trang 45 dòng | 29,5 giây | 19-21 giây | 14-15 giây |
| Văn bản liên quan, 12 ứng viên | 15-32 giây | 9,5-19,5 giây | 5-12 giây |
| Thời hạn lưu trữ, 80 mục | 52-55 giây | chưa đo | 4-6 giây |
| Trích thông tin (mã không đổi) | 4,7 giây | 2,8 giây | 3,5-5,6 giây |

- Mã mới đọc golden ảnh xấu 61 trang ra chữ giống hệt mã cũ (1.108/1.565 dòng đúng trọn). Bộ 182 trang ảnh web thì 3 trang ra
  chữ khác, đúng trọn 2.627/3.060 dòng so với 2.626. Có lẽ do phối cảnh nay đo từ khung dòng tìm trên ảnh lớn, nhưng chưa xem riêng ba trang ấy.
- Mọi node của cụm đều không báo AVX2 trong `/proc/cpuinfo` dù hai dòng CPU này có hỗ trợ, tức máy ảo đang che tập lệnh ấy.
  Khi đó torch chạy ở mức `DEFAULT`, phần CNN của VietOCR mất khoảng 0,5 giây mỗi dòng trên một nhân. Bật AVX2 cho máy ảo có
  lẽ nhanh hơn nhiều, nhưng chưa đo.
- MTP của llama.cpp (đoán trước token) không giúp gì trên CPU này: đoán trúng 72% mà vẫn 11,4 token một giây so với 10,4.

## Con dấu

Lọc màu đỏ tìm con dấu chắc hơn `PP-DocLayout-S`; model này bỏ sót con dấu trên bản scan, còn `PP-DocLayout-M` thì
thấy.

## Môi trường chạy

- paddlepaddle 3.3.1 lỗi trên CPU Windows (oneDNN, `ConvertPirAttribute2RuntimeAttribute`); bản 3.2.2 chạy được.
- `Cfg.load_config_from_name` của VietOCR tải tệp cấu hình từ vocr.vn mỗi lần gọi. Vì vậy `trat/recognizer.py` lưu
  cấu hình và weights vào `model/vietocr/base/`.
- 27/11/2026: `tools/offline_check.py` chạy đọc chữ, tìm chỗ điền, tìm con dấu trên một trang khi mọi socket và DNS ra
  ngoài máy đều bị chặn: 0 lần gọi ra mạng. Lệnh `read_page` và `score` chạy dưới cùng kiểu chặn đó cũng
  ra 0 lần gọi ra mạng. Một lần `finetune` 20 iter cũng vậy.

## Nguồn dữ liệu

PDF công khai dùng để thử được ghi kèm link trong `pages/public/sources.txt`.
