# Ghi chép tìm hiểu

Đo trên laptop của chủ repo (RTX 4050 6 GB để train, CPU để chạy), 25-27/11/2026. Kết quả gốc nằm trong
`experiments/scores/all.txt` và `out/eval_base.log`. Tệp sau không có trong Git; nó là output của lệnh ở mục Chỗ điền
số và ngày.

Mười tác vụ của hệ thống, tác vụ nào đã làm và model ứng viên cho từng tác vụ: [models-for-tasks.md](models-for-tasks.md).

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

## Chỗ điền số và ngày

Chạy `python -m scripts.eval_fields pages/public` trên 21 PDF có lớp text, mỗi PDF thêm ba bản scan giả lập: dòng số
đạt 21/21 trên bản sạch và 62/63 trên bản scan; dòng ngày đạt 20/21 trên bản sạch và 53/63 trên bản scan. Mười lần trượt
đều lệch 10-20 mm, tức bắt nhầm sang dòng khác, phần lớn ở `p23`, `p26`, `p28`. OCR phần đầu trang trên CPU: trung vị
2,54 giây, lâu nhất 3,45 giây.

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
