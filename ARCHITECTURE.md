# Kiến trúc

Những gì đang có trên `main`. Chỉ ghi sự thật.

## Thư mục

```
trat-ai/
├── trat/          thư viện dùng chung, scripts/ và server/ đều import
├── scripts/       lệnh chạy tay hay chạy nền: python -m scripts.<tên> ...
├── server/        FastAPI: API, hàng chờ, bộ label, SQLite
├── web/           React 19, Vite, Tailwind 4
├── tools/         offline_check.py
├── docs/          vision, conventions, research, decisions
└── experiments/scores/   điểm CER đã chấm
```

Mọi lệnh chạy từ thư mục gốc của repo.

## Một trang văn bản đi qua những gì

1. **Ảnh trang.** `trat/pdf_text.py` vẽ PDF thành ảnh 150 DPI bằng pypdfium2. PDF có lớp text thì đọc thẳng chữ và
   toạ độ, không cần OCR.
2. **Tìm dòng chữ.** PaddleOCR `PP-OCRv6_small_det` tìm khung từng dòng.
3. **Đọc chữ trong dòng.** VietOCR `vgg_seq2seq` đọc từng khung. `trat/recognizer.py` lưu cấu hình và weights gốc vào
   `model/vietocr/base/` ngay lần đầu, từ đó không tải gì khi chạy. Bản fine-tune nằm ở `model/vietocr/`, mỗi tệp
   `<tên>.pth` có tệp `<tên>.pth.json` bên cạnh ghi các bộ label đã dùng để train.
4. **Luật bố cục.** `trat/layout_rules.py` lấy Quốc hiệu làm mốc để tìm dòng số ("Số: .../...") và dòng ngày ("<địa
   danh>, ngày ... tháng ... năm ..."), rồi tìm khoảng trống cần điền. `trat/reader.py` gom bước 1-3 cho phần đầu trang.
5. **Con dấu.** Lọc vùng màu đỏ, thêm `PP-DocLayout-M` cho bản scan không màu.

## Thư viện trat/

| Tệp | Làm gì |
|---|---|
| `__init__.py` | `ROOT` của repo; trỏ PaddleX vào `model/paddlex` và tắt bước hỏi máy chủ model, để chạy được khi không có mạng |
| `pdf_text.py` | mở PDF, vẽ trang, lấy chữ và toạ độ từ lớp text |
| `layout_rules.py` | gom chữ thành hàng, tìm dòng số, dòng ngày và chỗ điền |
| `recognizer.py` | nạp VietOCR từ `model/vietocr/base/` hay từ tệp fine-tune |
| `reader.py` | đọc phần đầu trang (lớp text hay OCR), vẽ chỗ điền lên ảnh |
| `scan.py` | giả lập bản scan từ ảnh sạch |

## Lệnh trong scripts/

| Lệnh | Làm gì |
|---|---|
| `read_page` | OCR một trang, ghi ảnh từng dòng và bộ label nháp vào `out/<trang>/` |
| `make_lines` | sinh ảnh dòng chữ tự sinh kèm label |
| `pdf_lines` | cắt dòng thật từ PDF có lớp text, chia train, val, test theo văn bản |
| `finetune` | fine-tune VietOCR trên danh sách label |
| `score` | tính CER của một model trên một danh sách label |
| `find_fields`, `eval_fields` | tìm chỗ điền số và ngày; đo trên PDF sạch và bản scan giả lập |
| `seal_check` | đo việc tìm con dấu trên PDF đã ký số |
| `inspect_pdf`, `plot_log` | xem nhanh PDF; vẽ đường loss từ log train |
| `run_all.sh` | train lần lượt nhiều cấu hình rồi chấm mọi model trên cùng các tập test |

## Web lab

- `server/` dùng FastAPI. Tệp thả lên, lịch sử chạy và cài đặt lưu trong SQLite ở `app_data/`. Mỗi lúc chỉ chạy một
  việc nền (`server/jobs.py`), việc nền gọi các lệnh trong `scripts/`, nhật ký ghi ở `app_data/jobs/`.
- Mỗi bộ label có một split (train, val, test, nháp), đoán theo tên tệp hay do người gán (`server/labels.py`). Máy chủ
  không cho train trên tập test, không cho chấm model trên bộ nó đã học.
- `web/` dựng ra `web/dist/`, FastAPI phục vụ luôn trang này.
- `start.ps1` nạp `.env` rồi bật máy chủ.

## Deploy

- `deploy/Dockerfile` dựng một image: stage đầu build `web/`, stage sau cài Python, torch bản CPU và `requirements.txt`.
  Model và dữ liệu không nằm trong image.
- `deploy/compose.yaml` chạy image đó, gắn `model/`, `app_data/` và các thư mục dữ liệu ở mục dưới vào container bằng
  bind mount, nên dựng lại container không mất gì.
- `.gitlab-ci.yml`: merge request chỉ chạy bước kiểm tra; commit trên `main` thì build image trên máy chủ deploy, push
  lên registry rồi deploy. Máy chủ, registry, đường dẫn đều là CI/CD variables, không ghi trong repo.

## Dữ liệu trên ổ (không có trong Git)

- `data/`, `datasets/`, `experiments/data/`, `experiments/lists/`, `out/`: tệp label (mỗi dòng `<đường dẫn ảnh>\t<chữ>`)
  và ảnh của chúng.
- `model/`: mọi model, git-ignore. `model/paddlex/official_models/` chứa model PaddleOCR (`PP-OCRv6_small_det`,
  `PP-DocLayout-M`), `model/vietocr/` chứa VietOCR gốc trong `base/` và các bản fine-tune. Chép thư mục `model/` theo là
  mang đủ model sang máy khác, không cần tải lại.
- `pages/public/`: PDF công khai dùng để thử, link nguồn ghi trong `pages/public/sources.txt`.
