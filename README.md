# Trát

Đọc văn bản hành chính tiếng Việt (bản scan, ảnh chụp, PDF đã ký số) bằng AI, chạy trên CPU, không cần mạng khi chạy.
Chữ *trát* (劄) là từ Hán Việt, thời xưa dùng để chỉ văn bản hành chính.

Mục tiêu và kế hoạch: [docs/vision.md](docs/vision.md). Cách dựng: [ARCHITECTURE.md](ARCHITECTURE.md).

## Cài đặt (Windows, PowerShell)

Cần Python 3.12 và Node 24.

```powershell
uv venv --python 3.12
uv pip install -r requirements.txt
# chỉ máy có GPU, để train
uv pip install torch==2.14.1 torchvision==0.29.1 --index-url https://download.pytorch.org/whl/cu126
cd web; npm ci; npm run build; cd ..
Copy-Item .env.example .env
```

Lần chạy đầu tải model PaddleOCR và weights gốc của VietOCR. Từ đó Trát chạy không cần mạng. Muốn kiểm tra thì chạy
`python tools/offline_check.py <ảnh trang>`.

## Chạy

```powershell
.\start.ps1
```

Rồi mở `http://127.0.0.1:8000` (host và port lấy từ `.env`). `TRAT_ADMIN_PASSWORD` để trống thì web không hỏi đăng
nhập, hợp khi chạy ở máy cá nhân. Các lệnh khác chạy từ thư mục gốc, ví dụ `python -m scripts.read_page <ảnh trang>`.

## Gọi từ hệ thống khác

Tạo key ở trang API key, rồi gọi `POST /v1/chat/completions` như gọi API của OpenAI. Tên model là một trong bốn model
`trat-*` mà [giới thiệu](.github/README.md) liệt kê. Chạy một model ở trang Chạy thử xong thì tab Gọi API có sẵn lệnh
curl gửi lại request ấy, chép ra dùng được ngay.
