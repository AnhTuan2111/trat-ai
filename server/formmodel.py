"""trat-form: đọc một biểu mẫu đã OCR rồi điền các trường theo khuôn JSON client gửi kèm (issue #58).

Bốn model trat-* kia mỗi model làm một việc cố định trên văn bản hành chính, còn biểu mẫu thì mỗi loại một khuôn:
tờ khai báo chí có cơ quan, đoàn phóng viên, chương trình hoạt động; tờ khác lại có trường khác. Nên tác vụ này không
train riêng mà dùng Gemma 4 E2B, một language model đọc hiểu tiếng Việt, và client nói khuôn cần điền bằng chính
`response_format` của chuẩn API OpenAI.

Trát không tự chạy Gemma trong tiến trình của mình mà gọi llama.cpp qua HTTP (biến môi trường TRAT_LLM_URL), vì
llama.cpp dựng grammar từ khuôn JSON rồi ép model chỉ sinh được token hợp lệ. Nhờ thế câu trả lời không bao giờ hỏng
khuôn, không phải hỏi lại lần hai, và model không điền được mã ngoài danh sách client liệt kê trong `enum`.

Đo ngày 17/12/2026 trên bảy tờ khai báo chí, Gemma 4 E2B Q4_K_M: 288/288 trường đúng trên GPU trong 58 giây,
286/288 trên 6 nhân CPU trong 216 giây.
"""
import json
import os
import urllib.error
import urllib.request

URL = os.environ.get("TRAT_LLM_URL", "http://127.0.0.1:8080")
TIMEOUT = int(os.environ.get("TRAT_LLM_TIMEOUT", "600"))


class LlmError(RuntimeError):
    """llama.cpp không trả lời được; provider đổi thành lỗi 502 cho client."""


def ask(body: dict) -> dict:
    """Chuyển tiếp request sang llama.cpp, trả nguyên phần answer của nó.

    Giữ lại messages, response_format và temperature của client; model thì thay bằng tên model llama.cpp đang nạp,
    vì client gọi bằng tên của Trát ("trat-form") chứ không biết tên tệp GGUF.
    """
    payload = {
        "model": os.environ.get("TRAT_LLM_MODEL", "gemma"),
        "messages": body.get("messages", []),
        "temperature": body.get("temperature", 0),
    }
    for key in ("response_format", "max_tokens", "stop", "seed"):
        if body.get(key) is not None:
            payload[key] = body[key]
    request = urllib.request.Request(
        URL.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    key = os.environ.get("TRAT_LLM_KEY")
    if key:
        request.add_header("Authorization", "Bearer " + key)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        raise LlmError(f"llama.cpp trả {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LlmError(f"không gọi được llama.cpp ở {URL}: {e}") from e


def content(body: dict) -> tuple[str, dict]:
    """Chữ model trả về, kèm số token của lần gọi ấy để provider ghi vào usage."""
    answer = ask(body)
    choices = answer.get("choices") or []
    if not choices:
        raise LlmError("llama.cpp trả lời không có choices")
    return (choices[0].get("message") or {}).get("content") or "", answer.get("usage") or {}
