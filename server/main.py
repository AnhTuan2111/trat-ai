"""API của Trát và trang web dựng sẵn trong web/dist.

Chạy từ thư mục gốc của repo:
    python -m uvicorn server.main:app --port 8000
rồi mở http://localhost:8000

Trang web gồm bốn trang: Chạy thử (server/api_try.py: tệp, đầu vào, lần chạy thử, ghi số và ngày), Model và API key (server/api_admin.py: phiên bản,
số liệu, lịch sử lượt gọi, quyền của key) và Docs (chữ viết sẵn trong web). Provider cho hệ thống khác gọi nằm ở /v1 (server/provider.py).
"""
import signal
import threading
import time

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import api_admin, api_try, auth, calls, llm, provider, store
from .engine import Engine
from .store import ROOT

app = FastAPI(title="Trát")
app.middleware("http")(auth.guard)
app.include_router(provider.router)
app.include_router(api_try.router)
app.include_router(api_admin.router)
engine = Engine()
provider.engine = engine
engine.lite_weights = provider.lite_weights


@app.exception_handler(RequestValidationError)
async def broken_body(request: Request, problem: RequestValidationError):
    """Thân request /v1 không phải JSON thì trả lỗi theo khuôn OpenAI như mọi lỗi khác, thay cho khuôn riêng của FastAPI."""
    if request.url.path.startswith("/v1/"):
        first = problem.errors()[0] if problem.errors() else {}
        where = first.get("loc", ())[-1:]
        return provider.error(400, f"thân request không phải JSON hợp lệ{f', hỏng ở ký tự {where[0]}' if where and isinstance(where[0], int) else ''}")
    return await request_validation_exception_handler(request, problem)


class Login(BaseModel):
    username: str
    password: str


@app.get("/api/health")
def health():
    """Kubernetes và Docker hỏi đường này. Trong lúc nạp model thì trả 503, để chưa ai gửi văn bản tới một máy chủ còn nạp dở
    rồi phải chờ cả phút."""
    if not provider.ready():
        raise HTTPException(503, "đang nạp model")
    return {"ok": True}


@app.get("/api/auth/me")
def me(request: Request):
    if not auth.enabled():
        return {"user": None, "required": False}
    user = auth.session_user(request)
    if not user:
        raise HTTPException(401, "chưa đăng nhập")
    return {"user": user, "required": True}


@app.post("/api/auth/login")
def login(body: Login, request: Request, response: Response):
    if not auth.check_password(body.username, body.password):
        time.sleep(1)  # làm chậm việc đoán mật khẩu
        raise HTTPException(401, "Sai tên đăng nhập hoặc mật khẩu.")
    response.set_cookie(auth.COOKIE, auth.make_cookie(body.username), max_age=auth.LIFETIME, httponly=True,
                        samesite="lax", secure=auth.is_https(request))
    return {"user": body.username}


@app.post("/api/auth/logout")
def logout(response: Response):
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


def keep_sigterm() -> None:
    """Paddle lúc được import gắn handler của nó vào SIGTERM: Kubernetes báo tắt pod là tiến trình chết ngay, request đang trả lời dở bị
    ngắt. Import sẵn ở đây rồi trả SIGTERM về cho uvicorn, để nó ngừng nhận request mới và chờ các request đang chạy xong."""
    handler = signal.getsignal(signal.SIGTERM)
    try:
        import paddle
        paddle.disable_signal_handler()
    except ImportError:
        return
    if threading.current_thread() is threading.main_thread():
        signal.signal(signal.SIGTERM, handler)


@app.on_event("startup")
def warm_up():
    keep_sigterm()
    store.drop_running()
    calls.keep_clean()
    threading.Thread(target=provider.warmup, daemon=True).start()
    llm.keep_primed()


DIST = ROOT / "web" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}")
    def spa(path: str):
        # trang con như /try, /models do React tự dựng, máy chủ luôn trả index.html. index.html gửi kèm no-cache để
        # trình duyệt hỏi lại mỗi lần mở, không giữ bản cũ trỏ tới bản dựng trước sau khi deploy; tệp trong /assets có
        # mã băm trong tên nên vẫn lưu đệm được
        target = DIST / path
        if path and target.is_file():
            return FileResponse(target)
        return FileResponse(DIST / "index.html", headers={"Cache-Control": "no-cache"})
