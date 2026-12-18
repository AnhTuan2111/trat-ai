# OCR chữ viết tay

trat-ocr v5 đọc chữ in trên bản scan rất tốt nhưng gặp chữ viết tay thì sai gần hết: trên ba tập test chữ viết tay, tỉ lệ
ký tự sai (CER) của nó là 38%, 91% và 38%. Văn bản người dùng tải lên lại hay có chữ viết tay, như số và ngày điền bằng
bút, lời phê, phiếu viết tay. Ghi chép này kể dữ liệu chữ viết tay đã gom, cách train trat-ocr v6 từ v5 và điểm của hai
bản, đo ngày 12-13/12/2026. Ngày 16/12/2026 trat-ocr v7 thay v6 (issue #55).

## Dữ liệu

Các bộ dữ liệu chữ viết tay tiếng Việt công khai đều chỉ cho dùng phi thương mại. Trát không bán, nên tôi quyết định
dùng các bộ dưới đây; model train từ chúng cũng chỉ dùng phi thương mại.

| Bộ | Dùng | Giấy phép | Nhãn |
|---|---|---|---|
| HenryBui/vietnamese_handwriting_line_ocr (Hugging Face) | 7.229 dòng, giữ tập test 201 dòng của tác giả | không ghi | soát 10 dòng ngẫu nhiên, 10 khớp |
| Cinnamon AI Challenge, ảnh địa chỉ viết tay | 1.529 trên 1.838 ảnh, test 229 ảnh | không ghi | nhãn gốc là địa chỉ định viết chứ không phải chữ trong ảnh, nên đọc lại cả 1.838 ảnh, sửa 662 nhãn, bỏ 309 ảnh cắt mất chữ hay gạch xoá |
| Ảnh chụp chữ viết tay gom từ web | 4.756 dòng từ 418 ảnh, test 724 dòng | từng ảnh không rõ | cắt dòng rồi đọc tay từng dòng; soát 3 lượt, mỗi lượt 20 dòng ngẫu nhiên, khớp 19, 20, 19 |

VietHTR-Line và HANDS-VNOnDB không dùng: bộ đầu chưa được duyệt quyền tải, bộ sau chỉ cho để dữ liệu trên máy của trường
đại học và chỉ cho phát hành model cho học thuật.

Ảnh web chia train, test theo tờ giấy chứ không theo dòng, vì các dòng cùng một tờ có cùng nét chữ. Hai ảnh chụp lại
cùng một trang thì chỉ giữ một ảnh. `scripts/hw_data.py` dựng các bộ dòng (ảnh cao 64 px, tệp label `<ảnh><tab><chữ>`)
và trộn thêm dòng chữ in, một phần làm cũ như bản scan, để model không quên chữ in.

## Train

Cả hai lượt train bằng `scripts/finetune.py` trên GPU T4 (Kaggle, Colab), xuất bản có độ chính xác trên val cao nhất:

1. hwv5_12k: từ trat-ocr v5, trộn bộ chữ viết tay với danh sách train của v5, 12.000 bước, lr 2e-4.
2. hwv6_4k: từ hwv5_12k, danh sách train của v5 lặp hai lần cho chữ in chiếm khoảng hai phần ba (177.490 dòng), 4.000
   bước, lr 5e-5. Bản này phát hành thành trat-ocr v6.

Lượt hai có vì hwv5_12k đọc chữ in sạch kém v5: trên `real_test` mẫu nó sai 21 dòng, v5 sai 5. Xem ảnh cả 31 dòng
hwv5_12k sai mà v5 đọc được thì thấy 17 dòng là dấu chấm, dấu phẩy cuối dòng: ảnh có dấu đó nhưng nhãn test thiếu, nên
hwv5_12k đọc đúng còn v5 học theo nhãn mà bỏ dấu. Các tập test chữ in vì vậy hơi thiệt cho bản nào đọc ra dấu cuối dòng.

## Kết quả

Các tập dòng chấm bằng `python -m scripts.score <tệp label> --weights <pth>`, chữ viết tay chạy trên CPU, còn lại trên
GPU. Dòng số ký hiệu chấm bằng `scripts.bench_number_ocr` ở 150 dpi. Bài người ký cả văn bản OCR mọi trang của 229 bản
scan test, bỏ mực màu phần dưới trang, rồi chấm bằng `scripts.bench_doc`. Kết quả của v6 nằm ở
`experiments/scores/ocrv6.txt` và thư mục `ocrv6/` cạnh nó, hai bài đo sau nằm ở `number_ocr_bench_v6_150.json` và
`ocrv6_e2e.json`. Số của v5 lấy từ `experiments/scores/ocr28.txt`, riêng hai bài đo sau thì chạy lại cùng lượt với v6.

| Tập | v5 | v6 |
|---|---|---|
| Chữ viết tay, ảnh web (724 dòng), CER | 38,29% | 6,20% |
| Chữ viết tay, Cinnamon (229 dòng), CER | 91,16% | 4,66% |
| Chữ viết tay, HenryBui (201 dòng), CER | 37,92% | 10,75% |
| `real_test_scan` (24.034 dòng), ký tự sai | 1.805 | 1.269 |
| `test_sample` chữ in sạch (2.000 dòng), ký tự sai | 33 | 34 |
| `test_sample_scan` (2.000 dòng), dòng sai | 108 | 51 |
| `gov_test_scan` (954 dòng), ký tự sai | 48 | 22 |
| `test_quotes` (652 dòng), đọc đúng ngoặc kép | 649 | 650 |
| Dòng số ký hiệu bản scan thật, đúng cả số | 199/211 | 198/211 |
| Dòng tên người ký bản scan thật | 361/372 | 360/372 |
| Người ký đúng, 229 bản scan | 178 | 177 |
| `syn_test` (200 dòng tự sinh), dòng sai | 8 | 25 |

Ở bài người ký cả văn bản, 13 văn bản đổi kết quả giữa hai bản; xem từng văn bản thì v6 đọc đúng dấu ở 6 tên mà v5 đọc
sai ("Đặng", "Thị", "Anh"), còn v5 đúng ở 3 tên mà v6 sai. Bài đo so tên sau khi bỏ dấu nên phần v6 hơn ở dấu không hiện
ra trong số 177 và 178.

`syn_test` là dòng tự sinh có con dấu đỏ đè lên chữ. v6 đọc kém hơn hẳn trên những dòng này (có dòng "lưu trữ" thành
"hải trất"), nên chữ bị dấu đỏ đè là chỗ cần train thêm. Trên bản scan thật, bước bỏ mực màu trước khi OCR (issue #27)
đã gỡ phần lớn dấu đỏ, nên hai bài đo trên bản scan thật gần như không đổi.
