<p align="center">
  <img src="../web/public/favicon.svg" width="96" alt="Logo Trát: con dấu son, chữ 劄">
</p>

<h1 align="center">Trát</h1>

<p align="center">Đọc văn bản hành chính tiếng Việt bằng AI, chạy trên CPU, không cần mạng.</p>

Văn bản hành chính đến tay người xử lý thường là bản scan, ảnh chụp hay PDF đã ký số. Trát đọc chữ trên những trang đó,
tìm chỗ điền số và ngày, tìm con dấu, rồi trả kết quả cho hệ thống quản lý văn bản. Mọi model chạy ngay trên máy chủ của
người dùng, nên văn bản không phải gửi ra ngoài.

Chữ *trát* (劄) là từ Hán Việt, thời xưa dùng để chỉ văn bản hành chính. Logo là con dấu son khắc chữ ấy.

![Trang Chạy thử: một công văn scan, các dòng chữ đọc được và chỗ điền số, ngày được khoanh lại](assets/playground.png)

## Làm được gì

- **Đọc chữ cả trang.** PP-OCRv6 tìm dòng chữ, VietOCR đọc từng dòng. Bản VietOCR fine-tune sai 0,08% số ký tự trên
  tập test gồm các dòng thật cắt từ PDF.
- **Tìm chỗ điền số và ngày** theo bố cục văn bản quy định ở Nghị định 30/2020/NĐ-CP. PDF có lớp text thì đọc thẳng,
  bản scan thì đi qua OCR.
- **Tìm con dấu** trên trang scan.
- **Web lab** để thử model trên tệp thật, gắn label, gom dataset, fine-tune và so model trên cùng một tập test.

Các tác vụ khác (trích thông tin, phân loại, tóm tắt) đang làm, kế hoạch ở [docs/vision.md](../docs/vision.md).

## Chạy thử

Cần Python 3.12 và Node 24. Trên Windows, PowerShell:

```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
cd web; npm ci; npm run build; cd ..
Copy-Item .env.example .env
.\start.ps1
```

Rồi mở `http://127.0.0.1:8000`. Lần chạy đầu tải model PaddleOCR và weights gốc của VietOCR; từ đó Trát chạy không cần
mạng, kiểm tra bằng `python tools/offline_check.py <ảnh trang>`.

## Đọc thêm

- [ARCHITECTURE.md](../ARCHITECTURE.md): code chia thế nào, một trang văn bản đi qua những bước nào.
- [docs/research/](../docs/research/README.md): đã đo và đã tìm hiểu gì, kèm nguồn.
- [docs/decisions/](../docs/decisions/README.md): vì sao chọn cách này.
