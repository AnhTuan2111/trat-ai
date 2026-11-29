# Kiến trúc

Những gì đang có trên `main`. Chỉ ghi sự thật.

## Thư mục

```
trat-ai/
├── trat/          thư viện dùng chung, scripts/ và server/ đều import
├── scripts/       lệnh chạy tay hay chạy nền: python -m scripts.<tên> ...
├── server/        FastAPI: API, hàng chờ, dataset, SQLite
├── web/           React 19, Vite, Tailwind 4
├── tools/         offline_check.py
├── docs/          vision, conventions, research, decisions
└── experiments/scores/   điểm CER đã chấm
```

Mọi lệnh chạy từ thư mục gốc của repo.

## Một trang văn bản đi qua những gì

1. **Ảnh trang.** `trat/pdf_text.py` render PDF thành ảnh 150 DPI bằng pypdfium2. PDF có lớp text thì đọc thẳng chữ và
   toạ độ, không cần OCR.
2. **Tìm dòng chữ.** PaddleOCR `PP-OCRv6_small_det` tìm khung từng dòng.
3. **Đọc chữ trong dòng.** VietOCR `vgg_seq2seq` đọc từng khung. `trat/recognizer.py` lưu cấu hình và weights gốc vào
   `model/vietocr/base/` ngay lần đầu, từ đó không tải gì khi chạy. Bản fine-tune nằm ở `model/vietocr/`.
   Cạnh mỗi tệp `<tên>.pth` có tệp `<tên>.pth.json` ghi các dataset đã dùng để train.
4. **Luật bố cục.** `trat/layout_rules.py` lấy Quốc hiệu làm mốc để tìm dòng số ("Số: .../...") và dòng ngày ("<địa
   danh>, ngày ... tháng ... năm ..."), rồi tìm chỗ điền. `trat/reader.py` gom bước 1-3 cho phần đầu trang.
5. **Con dấu.** `server/engine.py` lọc vùng màu đỏ và chạy thêm `PP-DocLayout-M`, để bản scan không màu vẫn tìm
   được con dấu.

## Thư viện trat/

| Tệp | Làm gì |
|---|---|
| `__init__.py` | `ROOT` của repo; trỏ PaddleX vào `model/paddlex` và tắt bước hỏi máy chủ model, để chạy được khi không có mạng |
| `pdf_text.py` | mở PDF, render trang, lấy chữ và toạ độ từ lớp text; `open_pdf(forms=True)` vẽ cả ô chữ ký của văn bản ký số |
| `layout_rules.py` | gom chữ thành hàng, tìm dòng số, dòng ngày và chỗ điền |
| `recognizer.py` | nạp VietOCR từ `model/vietocr/base/` hay từ tệp fine-tune |
| `reader.py` | đọc phần đầu trang (lớp text hay OCR), vẽ chỗ điền lên ảnh |
| `scan.py` | giả lập bản scan từ ảnh sạch |

## Lệnh trong scripts/

| Lệnh | Làm gì |
|---|---|
| `read_page` | OCR một trang, ghi ảnh từng dòng và dataset nháp vào `out/<trang>/` |
| `make_lines` | sinh ảnh dòng chữ kèm label |
| `pdf_lines` | cắt dòng thật từ PDF có lớp text, chia train, val, test theo văn bản |
| `finetune` | fine-tune VietOCR trên dataset train và val |
| `score` | tính CER của một model trên một dataset |
| `find_fields`, `eval_fields` | tìm chỗ điền số và ngày; đo trên PDF sạch và bản scan giả lập |
| `seal_check` | đo việc tìm con dấu trên PDF đã ký số |
| `inspect_pdf`, `plot_log` | xem nhanh PDF; vẽ đường loss từ log train |
| `run_all.sh` | train lần lượt nhiều cấu hình rồi chấm mọi model trên cùng các tập test |
| `gov_docs` | tải văn bản kèm đáp án (số, ngày, loại, trích yếu, người ký) từ cổng văn bản Chính phủ vào `datasets/docs` |
| `doc_text` | lấy chữ trang đầu, trang cuối của từng văn bản, từ lớp text hay OCR, kèm ô chữ ký |
| `train_doc` | fine-tune BamiBERT cho phân loại và trích thông tin |
| `bench_doc` | chấm trat-extract, trat-classify theo từng loại chữ đầu vào |

## Web lab

- `server/` dùng FastAPI. Tệp thả lên, lịch sử chạy và cài đặt lưu trong SQLite ở `app_data/`. Mỗi lúc chỉ chạy một
  việc nền (`server/jobs.py`). Việc nền gọi các lệnh trong `scripts/` và ghi log ở `app_data/jobs/`.
- Mỗi dataset có một split (train, val, test, nháp), đoán theo tên tệp hay do người gán (`server/labels.py`). Server
  không cho train trên tập test, không cho chấm model trên dataset nó đã học.
- Lệnh `npm run build` của web build ra `web/dist/`, và FastAPI phục vụ luôn trang này.
- `start.ps1` nạp `.env` rồi bật server.
- Đặt `TRAT_ADMIN_PASSWORD` thì mọi đường `/api` cần đăng nhập (`server/auth.py`): một tài khoản lấy từ biến môi trường,
  cookie phiên ký bằng HMAC, không lưu ở server. Để trống thì không cần đăng nhập.
- Đặt `TRAT_GPU_WORKER=1` thì server không tự chạy việc fine-tune và chấm điểm mà để GPU worker nhận (`server/worker.py`,
  `tools/gpu_worker.py`). Vì sao làm vậy: [docs/decisions/0001-gpu-worker.md](docs/decisions/0001-gpu-worker.md).

## Provider cho hệ thống quản lý văn bản

- `server/provider.py` mở `/v1/models` và `/v1/chat/completions` theo chuẩn API của OpenAI, xác thực bằng
  `TRAT_API_TOKEN`. Hệ thống thêm Trát làm một kết nối model rồi chọn model `trat-*` cho từng tác vụ.
- `trat-ocr` OCR cả trang bằng model VietOCR mặc định của web lab; `trat-sign-layout` dùng luật bố cục trên các dòng hệ
  thống gửi kèm; `trat-extract`, `trat-classify` dùng hai bản BamiBERT ở `model/doc/type` và `model/doc/fields`
  (`trat/docmodel.py`).
- Trường Trát chưa làm được, hay đoạn model lấy ra có độ tin cậy dưới 0,5, thì trả `null`.

## Deploy

- `deploy/Dockerfile` dựng một image: stage đầu build `web/`, stage sau cài Python, torch bản CPU và `requirements.txt`.
  Model và dữ liệu không nằm trong image.
- `deploy/compose.yaml` chạy image đó, gắn `model/`, `app_data/` và các thư mục dữ liệu ở mục dưới vào container bằng
  bind mount, nên dựng lại container không mất gì.
- `.gitlab-ci.yml`: merge request chỉ chạy bước kiểm tra; commit trên `main` thì build image trên máy chủ deploy, push
  lên registry rồi deploy. Máy chủ, registry, đường dẫn đều là CI/CD variables, không ghi trong repo.

## Dữ liệu trên ổ (không có trong Git)

- `data/`, `datasets/`, `experiments/data/`, `experiments/lists/`, `out/`: các dataset (tệp .txt, mỗi dòng
  `<đường dẫn ảnh>\t<chữ>`) và ảnh của chúng.
- `model/`: mọi model, git-ignore. `model/paddlex/official_models/` chứa model PaddleOCR (`PP-OCRv6_small_det`,
  `PP-DocLayout-M`), `model/vietocr/` chứa VietOCR gốc trong `base/` và các bản fine-tune. Chép thư mục `model/` sang máy
  khác là đủ model, máy đó không cần tải lại.
- `pages/public/`: PDF công khai dùng để thử, link nguồn ghi trong `pages/public/sources.txt`.
