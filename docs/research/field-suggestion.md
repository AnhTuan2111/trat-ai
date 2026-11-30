# Gợi ý lĩnh vực theo danh sách của cơ quan

Đo ngày 30/11/2026 trên laptop của chủ repo, train và chấm đều trên CPU (6 thread), cho issue #17. Hệ thống quản lý văn
bản gửi trích yếu kèm `catalogs.fields`, danh sách lĩnh vực do từng cơ quan tự đặt, và cần một tên trong danh sách đó
hoặc `null`. Cách máy chủ chọn tên ghi ở [../../ARCHITECTURE.md](../../ARCHITECTURE.md), mục Provider.

## Dữ liệu

Cổng vanban.chinhphu.vn không ghi lĩnh vực ở trang chi tiết văn bản, nhưng form tìm kiếm ở trang hệ thống văn bản lọc
được theo lĩnh vực. Lệnh `python -m scripts.gov_docs fields datasets/docs` dựa vào đó: nó tìm lần lượt từng nhóm văn
bản với từng lĩnh vực, lần tìm nào chạm giới hạn 500 kết quả thì tìm lại theo từng năm. Bộ đang có do bản nháp của chính
đoạn code này thu (bản nháp nằm ngoài repo), và lần tìm nào chạm giới hạn thì chỉ tìm lại trong năm 2026, 2025, 2024,
2013, 2012. 847 lần tìm ấy được chép thành `datasets/docs/fields-queries.jsonl` rồi gộp bằng `--merge-only`. Kết quả là 26.553 văn bản có
lĩnh vực, 79 lĩnh vực, khớp 5.769 trên 6.520 văn bản của `datasets/docs/meta.jsonl`.

`trat/fieldeval.py` bỏ "Lĩnh vực khác", các nhãn ghép có dấu phẩy, nhãn dưới 30 văn bản và văn bản gắn hơn 3 lĩnh vực,
nên còn 23.951 văn bản, 51 lĩnh vực. Văn bản chia theo mã băm MD5 của docid. Phần test có 4.821 văn bản; bỏ 603 văn bản
có trích yếu trùng phần train hay calib thì còn 4.218. Phần calib, giữ lại khỏi train để chọn ngưỡng, còn 1.027 sau khi
bỏ 147 trích yếu trùng. Phần train có 17.956 văn bản, nhưng mỗi lĩnh vực chỉ lấy tối đa 120 nên lượt train dùng 5.660.

Bộ của thuvienphapluat.vn trên Hugging Face cũng có nhãn lĩnh vực, nhưng chữ văn bản trong đó thuộc bản quyền của trang
nên không dùng ở đây.

## Train

```
python -m scripts.train_field datasets/docs/fields.jsonl --out model/field/field-e5-small-v1
```

Model gốc là `model/embed/intfloat__multilingual-e5-small`; 2 epoch mất 1.109 giây. Trên phần calib, ngưỡng cho tỷ lệ
xử lý đúng cao nhất là cosine 0,4546; số này ghi thành `min_cosine` trong `report.json` của model.

## Kết quả

```
python -m scripts.bench_field datasets/docs/fields.jsonl --model model/field/field-e5-small-v1 \
    --out experiments/scores/field_bench.json
```

Mỗi văn bản test sinh ba ca. Ca full đưa đủ 51 lĩnh vực của cổng. Ca sub đưa tên đúng cùng 1-7 tên khác, cỡ danh sách
của một cơ quan. Ca open đưa 2-8 tên đều sai, nên trả lời đúng là `null`. Cột "Xử lý đúng" tính trên ca sub và ca open:
gợi ý đúng tên, hay trả `null` khi danh sách không có tên đúng. Ba cột cuối đo ở ngưỡng: ca sub có gợi ý bao nhiêu phần,
trong các gợi ý đó bao nhiêu phần đúng, và ca open bị gợi ý bừa bao nhiêu phần.

| Cột | Tên cao nhất đúng, full | Tên cao nhất đúng, sub | Ngưỡng | Xử lý đúng | Sub có gợi ý | Gợi ý đúng | Open có gợi ý |
|---|---|---|---|---|---|---|---|
| keyword, đếm cặp tiếng trùng | 36,0% | 58,8% | 0,6667 (calib) | 67,8% | 47,3% | 90,7% | 7,2% |
| e5-small chưa train | 39,2% | 76,1% | 0,8426 (calib) | 61,4% | 57,5% | 83,9% | 25,4% |
| e5-small fine-tune | 60,9% | 90,8% | 0,4546 | 80,1% | 75,6% | 94,4% | 11,1% |
| `provider.suggest_field` | | | | 79,7% | 77,3% | 93,6% | 13,0% |

Dòng cuối gọi chính hàm máy chủ dùng: luật tên nằm nguyên trong trích yếu chạy trước model, và trả lời 25,5% số ca. Nhờ
luật này, số ca sub có gợi ý tăng từ 75,6% lên 77,3%. Ca open bị gợi ý bừa cũng tăng từ 11,1% lên 13,0%, vì trích yếu
nhắc tên một lĩnh vực sai trong danh sách thì luật vẫn lấy tên đó.

Danh sách càng dài thì model càng hay chọn sai. Với model fine-tune, tỷ lệ tên cao nhất là tên đúng ở ca sub đi từ 95,9%
khi danh sách có 2 tên xuống 82,9% khi có 8 tên; e5-small chưa train đi từ 89,9% xuống 64,7%.

Thời gian đo trên CPU laptop, lúc GPU đang train model OCR. Một lần `suggest_field` đi tới model mất trung vị 14 ms với
danh sách 2 tên và 17 ms với 51 tên, khi vector các tên đã có từ request trước. Request đầu của một danh sách mới phải mã hoá cả các
tên: 28 ms với 2 tên, 47 ms với 8 tên, 140 ms với 51 tên.

## Chưa đo được

Danh sách thật của cơ quan dùng tên mà cổng không có, như "Tín dụng", "Thanh toán" của ngân hàng, và chưa có văn bản nào
gắn nhãn theo những tên đó để chấm. Với trích yếu "Về việc điều chỉnh lãi suất cho vay đối với khách hàng doanh nghiệp"
và danh sách "Tín dụng", "Kế toán", model cho "Kế toán" cosine 0,411, cao hơn "Tín dụng" 0,306. Cả hai dưới ngưỡng nên
máy chủ trả `null`, nhưng ví dụ ấy cho thấy model chưa học được tên ngoài bộ nhãn của cổng. Số đo với tên chưa gặp lúc
train chỉ có ở bản nháp chạy trên bộ thuvienphapluat.vn, ghi trong issue #17.
