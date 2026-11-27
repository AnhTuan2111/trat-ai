# Bật Trát: máy chủ FastAPI phục vụ cả API lẫn trang web đã dựng trong web/dist.
# Cấu hình lấy từ .env (chép từ .env.example). Mở http://<TRAT_HOST>:<TRAT_PORT> sau khi thấy "Uvicorn running".
# Sửa giao diện thì chạy thêm "npm run dev" trong thư mục web rồi mở http://localhost:5173.
Set-Location $PSScriptRoot
if (Test-Path .env) {
    foreach ($line in Get-Content .env) {
        # bỏ dòng trống, dòng chú thích; biến để trống thì giữ giá trị mặc định
        if ($line -match '^\s*([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.+?)\s*$') {
            Set-Item -Path "env:$($Matches[1])" -Value $Matches[2]
        }
    }
}
if (-not $env:TRAT_HOST) { $env:TRAT_HOST = "127.0.0.1" }
if (-not $env:TRAT_PORT) { $env:TRAT_PORT = "8000" }
if (-not $env:PYTHONUTF8) { $env:PYTHONUTF8 = "1" }
.venv\Scripts\python.exe -m uvicorn server.main:app --host $env:TRAT_HOST --port $env:TRAT_PORT
