"""Hai tác vụ chạy bằng language model: trat-form (issue #58) và trat-chat (issue #59).

trat-form đọc một biểu mẫu đã OCR rồi điền các trường theo khuôn JSON client gửi kèm.

Bốn model trat-* kia mỗi model làm một việc cố định trên văn bản hành chính, còn biểu mẫu thì mỗi loại một khuôn:
tờ khai báo chí có cơ quan, đoàn phóng viên, chương trình hoạt động; tờ khác lại có trường khác. Nên tác vụ này không
train riêng mà dùng Gemma 4 E2B, một language model đọc hiểu tiếng Việt, và client nói khuôn cần điền bằng chính
`response_format` của chuẩn API OpenAI.

Trát không tự chạy Gemma trong tiến trình của mình mà gọi llama.cpp qua HTTP (biến môi trường TRAT_LLM_URL), vì
llama.cpp dựng grammar từ khuôn JSON rồi ép model chỉ sinh được token hợp lệ. Nhờ thế câu trả lời không bao giờ hỏng
khuôn, không phải hỏi lại lần hai, và model không điền được mã ngoài danh sách client liệt kê trong `enum`.

trat-chat trả lời câu hỏi của người dùng và gọi công cụ mà client mô tả trong `tools`, cũng theo chuẩn API OpenAI.
Client giữ vòng lặp gọi công cụ: Trát chuyển tiếp lời gọi model sang llama.cpp rồi trả nguyên lời đáp, gồm cả
`tool_calls`, nên client tự chạy công cụ và hỏi tiếp lượt sau. Chuyển tiếp được cả luồng SSE khi client gửi
`stream: true`.

Đo ngày 17/12/2026 trên bảy tờ khai báo chí, Gemma 4 E2B Q4_K_M: 288/288 trường đúng trên GPU trong 58 giây,
286/288 trên 6 nhân CPU trong 216 giây. Đo ngày 18/12/2026 trên 80 câu hỏi của trợ lý quản lý phóng viên: chọn đúng
công cụ và tham số 77/80 câu, Gemini qua gateway ngoài được 80/80.
"""
import json
import os
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path

from trat import HOME

from . import releases

URL = os.environ.get("TRAT_LLM_URL", "http://127.0.0.1:8080")
TIMEOUT = int(os.environ.get("TRAT_LLM_TIMEOUT", "600"))


class LlmError(RuntimeError):
    """llama.cpp không trả lời được; provider đổi thành lỗi 502 cho client."""


_adapter: dict = {"at": 0.0, "id": None}


def chat_adapter() -> int | None:
    """Số thứ tự của adapter LoRA cho trat-chat mà llama.cpp đang nạp; None khi pod chạy Gemma gốc. Hỏi lại sau mỗi năm phút, vì
    pod llama.cpp dựng lại độc lập với Trát.

    Adapter dạy Gemma gọi công cụ ngay, không viết đoạn suy nghĩ khoảng 500 token trước đó, nên trên CPU của cụm một lượt hỏi còn
    vài giây thay vì gần một phút (issue #59)."""
    if time.time() - _adapter["at"] > 300:
        found = None
        try:
            with urllib.request.urlopen(URL.rstrip("/") + "/lora-adapters", timeout=3) as answer:
                found = next((a.get("id", 0) for a in json.load(answer) if "chat" in str(a.get("path", ""))), None)
        except (OSError, ValueError):
            pass
        _adapter.update(at=time.time(), id=found)
    return _adapter["id"]


# Mô tả công cụ và lời nhắc hệ thống của client trat-chat gần nhất. Chỉ giữ hai phần này, không giữ câu hỏi hay câu trả lời.
TOOLS_FILE = HOME / "app_data" / "chat_tools.json"
PRIME_EVERY = 300
_last_chat = {"at": 0.0, "head": None}


# trần độ dài một câu trả lời khi client không đặt: câu dài nhất đo được khoảng 1.300 token (danh sách 20 hồ sơ)
MAX_ANSWER = 2048


def looping(text: str) -> bool:
    """Câu trả lời đang lặp: đoạn cuối trùng khít đoạn liền trước nó. Đoạn từ 60 ký tự thì lặp một lần là đủ kết luận, đoạn 25-59 ký tự
    phải lặp hai lần. Hai dòng danh sách của hai bản ghi khác nhau không trùng khít nên không bị nhầm."""
    for size in range(25, min(700, len(text) // 2) + 1):
        times = 2 if size >= 60 else 3
        last = text[-size:]
        if len(text) >= size * times and text[-size * times:] == last * times and sum(c.isalpha() for c in last) >= 10:
            return True
    return False


def merge_system(messages: list) -> list:
    """Ghép tin hệ thống ở đầu cuộc trò chuyện vào câu hỏi đầu tiên của người dùng.

    Để riêng thì Gemma bỏ qua nhiều câu đáng ra phải tra: đo ngày 24/12/2026 trên 70 câu hỏi của trợ lý, cùng adapter và cùng danh sách
    công cụ, để riêng đúng 61, ghép vào đúng 65 (issue #59). Adapter cũng train trên kiểu ghép."""
    if not messages or messages[0].get("role") not in ("system", "developer"):
        return messages
    rules, rest = messages[0].get("content") or "", messages[1:]
    if not isinstance(rules, str):
        rules = "\n".join(part.get("text", "") for part in rules if part.get("type") == "text")
    first = next((i for i, m in enumerate(rest) if m.get("role") == "user"), None)
    if first is None or not rules.strip():
        return messages
    asked = rest[first].get("content") or ""
    joined = (f"{rules}\n\n{asked}" if isinstance(asked, str)
              else [{"type": "text", "text": f"{rules}\n\n"}, *asked])
    return [*rest[:first], {**rest[first], "content": joined}, *rest[first + 1:]]


def remember(tools: list, messages: list = (), path: Path | None = None) -> None:
    _last_chat["at"] = time.time()
    first = messages[0] if messages else {}
    rules = first.get("content") if first.get("role") == "system" else None
    head = {"tools": tools, "system": rules if isinstance(rules, str) else ""}
    if head == _last_chat["head"]:
        return
    _last_chat["head"] = head
    try:
        (path or TOOLS_FILE).write_text(json.dumps(head, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # không ghi được thì chỉ mất phần đọc trước


def prime(path: Path | None = None) -> bool:
    """Cho llama.cpp đọc trước mô tả công cụ và lời nhắc hệ thống, phần đầu của mọi lời nhắc trat-chat, rồi giữ trong bộ đệm. Chưa đọc
    trước thì câu hỏi đầu tiên sau khi pod khởi động mất 17 giây trên cụm, các câu sau 2-3 giây. Còn trong bộ đệm rồi thì gọi lại gần như
    không tốn gì."""
    head = None
    # chưa ai trò chuyện trên máy này thì lấy phần đầu đi kèm bản model, nếu bản ấy có (cài mới, hay app_data là ổ tạm)
    for file in (path or TOOLS_FILE, None if path else releases.path("trat-chat", "head")):
        try:
            head = head or (json.loads(file.read_text(encoding="utf-8")) if file else None)
        except (OSError, ValueError):
            pass
    if not head:
        return False
    if isinstance(head, list):  # tệp của bản trước chỉ có mô tả công cụ
        head = {"tools": head}
    messages = [{"role": "system", "content": head.get("system") or ""}, {"role": "user", "content": "."}]
    ask({"model": "trat-chat", "messages": messages if head.get("system") else messages[1:], "tools": head.get("tools"), "max_tokens": 1})
    return True


def keep_primed() -> None:
    """Đọc trước lúc khởi động, rồi năm phút một lần khi không ai trò chuyện: pod llama.cpp có thể đã dựng lại, hay tác vụ khác đã đẩy phần
    ấy ra khỏi bộ đệm. Đang có người trò chuyện thì thôi, để khỏi đẩy mất cuộc trò chuyện của họ."""
    def loop() -> None:
        while True:
            if time.time() - _last_chat["at"] > PRIME_EVERY:
                try:
                    prime()
                except LlmError:
                    pass  # pod llama.cpp chưa lên, lần sau thử lại
            time.sleep(PRIME_EVERY)
    threading.Thread(target=loop, daemon=True).start()


def _payload(body: dict) -> dict:
    """Thân request gửi sang llama.cpp: giữ phần client gửi, thay tên model."""
    payload = {
        "model": os.environ.get("TRAT_LLM_MODEL", "gemma"),
        "messages": body.get("messages", []),
        "temperature": body.get("temperature", 0),
    }
    # chat_template_kwargs đi thẳng vào template Jinja của model. Gemma đọc enable_thinking ở đó: đặt false thì nó bỏ
    # phần suy nghĩ. Đo ngày 18/12/2026 trên bảy tờ khai có đáp án đọc tay: tắt thì xong trong 194 giây thay vì 244
    # nhưng chỉ đúng 281/288 trường thay vì 288/288, nên việc cần chính xác thì để nguyên. reasoning_budget của
    # llama.cpp chỉ nhận ở dòng lệnh, gửi trong thân request thì model vẫn suy nghĩ như thường.
    # stream_options đi cùng stream: client đặt include_usage thì llama.cpp thêm một mẩu cuối chỉ mang usage, nhờ
    # đó client đếm được token đã dùng. Bỏ khoá này thì mẩu ấy không có và client ghi nhận 0 token.
    for key in ("response_format", "tools", "tool_choice", "max_tokens", "stop", "seed", "top_p",
                "chat_template_kwargs", "stream_options"):
        if body.get(key) is not None:
            payload[key] = body[key]
    if body.get("model") == "trat-chat":
        payload["messages"] = merge_system(payload["messages"])
        payload.setdefault("max_tokens", MAX_ANSWER)
    if body.get("model") == "trat-chat" and body.get("tools"):
        adapter = chat_adapter()
        if adapter is not None:
            payload["lora"] = [{"id": adapter, "scale": 1.0}]
            # adapter train ở chế độ tắt suy nghĩ; client tự bật thì theo client
            payload["chat_template_kwargs"] = {"enable_thinking": False, **(body.get("chat_template_kwargs") or {})}
    return payload


def ask(body: dict) -> dict:
    """Chuyển tiếp request sang llama.cpp, trả nguyên phần answer của nó.

    Giữ lại messages, response_format, tools và temperature của client; model thì thay bằng tên model llama.cpp đang
    nạp, vì client gọi bằng tên của Trát ("trat-form", "trat-chat") chứ không biết tên tệp GGUF.
    """
    payload = _payload(body)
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


def message(body: dict) -> tuple[dict, dict]:
    """Nguyên tin nhắn model trả về, kèm số token. Dùng cho trat-chat, vì tin nhắn có thể chứa tool_calls."""
    answer = ask(body)
    choices = answer.get("choices") or []
    if not choices:
        raise LlmError("llama.cpp trả lời không có choices")
    return choices[0].get("message") or {}, answer.get("usage") or {}


def stream(body: dict, name: str) -> Iterator[bytes]:
    """Chuyển tiếp luồng SSE của llama.cpp, đổi tên model trong từng mẩu thành tên của Trát.

    Client như Spring AI gọi với `stream: true` rồi đọc từng mẩu; mẩu nào không đọc được thành JSON (dòng [DONE],
    dòng trống) thì chuyển tiếp nguyên văn.
    """
    payload = _payload(body)
    payload["stream"] = True
    request = urllib.request.Request(
        URL.rstrip("/") + "/v1/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Accept": "text/event-stream"},
    )
    key = os.environ.get("TRAT_LLM_KEY")
    if key:
        request.add_header("Authorization", "Bearer " + key)
    said = ""
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            for line in answer:
                said += _text(line)
                if name == "trat-chat" and looping(said):
                    # Gemma đôi khi kể hết thông tin rồi lặp mãi một đoạn tới khi client hết kiên nhẫn. Dừng ở đây, rời khối with là
                    # đóng kết nối nên llama.cpp cũng thôi sinh.
                    end = {"object": "chat.completion.chunk", "model": name, "created": int(time.time()), "id": "chatcmpl-cut",
                           "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
                    yield b"data: " + json.dumps(end).encode("utf-8") + b"\n\n"
                    yield b"data: [DONE]\n\n"
                    return
                yield _rename(line, name)
    except urllib.error.HTTPError as e:
        raise LlmError(f"llama.cpp trả {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from e
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise LlmError(f"không gọi được llama.cpp ở {URL}: {e}") from e


def _text(line: bytes) -> str:
    """Chữ câu trả lời trong một dòng SSE, rỗng khi dòng ấy không mang chữ."""
    if not line.startswith(b"data: {"):
        return ""
    try:
        choices = json.loads(line[6:]).get("choices") or [{}]
    except ValueError:
        return ""
    return (choices[0].get("delta") or {}).get("content") or ""


def _rename(line: bytes, name: str) -> bytes:
    """Một dòng SSE với trường model đổi thành tên của Trát; dòng không phải JSON thì giữ nguyên."""
    if not line.startswith(b"data: "):
        return line
    try:
        chunk = json.loads(line[6:])
    except ValueError:
        return line
    if not isinstance(chunk, dict) or "model" not in chunk:
        return line
    chunk["model"] = name
    return b"data: " + json.dumps(chunk, ensure_ascii=False).encode("utf-8") + b"\n"
