"""Test cho server/llm.py: hai tác vụ trat-form (issue #58) và trat-chat (issue #59) chuyển tiếp gì sang llama.cpp,
lấy gì về, báo lỗi ra sao.

Không gọi model thật: một máy chủ HTTP nhỏ đứng thay llama.cpp, ghi lại request nó nhận được.
Chạy: python -m scripts.test_llm
"""
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

from server import llm

received: list[dict] = []
answer_code = 200
answer_body: dict = {}


class Fake(BaseHTTPRequestHandler):
    """Đứng thay llama.cpp: nhận request, cất lại, trả lời theo answer_code và answer_body."""

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        received.append(json.loads(self.rfile.read(length)))
        body = json.dumps(answer_body).encode("utf-8")
        self.send_response(answer_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def start() -> HTTPServer:
    server = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    llm.URL = f"http://127.0.0.1:{server.server_port}"
    return server


def test_forwards_messages_and_schema():
    """Khuôn JSON client gửi phải tới llama.cpp nguyên vẹn, vì chính nó dựng grammar ép model trả đúng khuôn."""
    global answer_body
    received.clear()
    schema = {"type": "object", "properties": {"pressAgency": {"type": ["string", "null"]}}}
    answer_body = {"choices": [{"message": {"content": '{"pressAgency": "Reuters"}'}}],
                   "usage": {"prompt_tokens": 120, "completion_tokens": 8, "total_tokens": 128}}
    text, usage = llm.content({
        "model": "trat-form",
        "messages": [{"role": "user", "content": "đọc tờ khai"}],
        "response_format": {"type": "json_schema", "json_schema": {"name": "to_khai", "schema": schema}},
    })
    sent = received[0]
    assert sent["messages"] == [{"role": "user", "content": "đọc tờ khai"}], sent["messages"]
    assert sent["response_format"]["json_schema"]["schema"] == schema, sent["response_format"]
    assert sent["temperature"] == 0, sent["temperature"]
    # tên model của Trát không gửi sang llama.cpp, vì llama.cpp chỉ nạp một tệp GGUF và gọi nó bằng tên khác
    assert sent["model"] != "trat-form", sent["model"]
    assert text == '{"pressAgency": "Reuters"}', text
    assert usage["completion_tokens"] == 8, usage


def test_keeps_the_temperature_the_client_asked_for():
    global answer_body
    received.clear()
    answer_body = {"choices": [{"message": {"content": "{}"}}]}
    llm.content({"messages": [], "temperature": 0.7})
    assert received[0]["temperature"] == 0.7, received[0]["temperature"]


def test_turns_an_error_from_llama_into_LlmError():
    """llama.cpp trả mã lỗi thì provider cần biết để đổi thành 502, không để nguyên lỗi HTTP lên client."""
    global answer_code, answer_body
    answer_code, answer_body = 400, {"error": {"message": "context quá dài"}}
    try:
        llm.content({"messages": []})
    except llm.LlmError as e:
        assert "400" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")
    finally:
        answer_code = 200


def test_says_where_it_called_when_nothing_answers():
    """Chưa dựng máy chủ llama.cpp thì lỗi phải nói rõ địa chỉ đã gọi, để người đọc log biết sửa TRAT_LLM_URL."""
    old = llm.URL
    llm.URL = "http://127.0.0.1:1"
    try:
        llm.content({"messages": []})
    except llm.LlmError as e:
        assert "127.0.0.1:1" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")
    finally:
        llm.URL = old


def test_complains_when_the_answer_has_no_choices():
    global answer_body
    answer_body = {"usage": {}}
    try:
        llm.content({"messages": []})
    except llm.LlmError as e:
        assert "choices" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")


def test_forwards_the_tools_the_client_described():
    """Danh sách công cụ phải tới llama.cpp nguyên vẹn, nếu không model không biết nó gọi được gì."""
    global answer_body
    received.clear()
    answer_body = {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function",
         "function": {"name": "search_reporters", "arguments": '{"query":"Yamada"}'}}]}}],
        "usage": {"completion_tokens": 7}}
    tools = [{"type": "function", "function": {"name": "search_reporters", "description": "Tìm phóng viên",
                                               "parameters": {"type": "object", "properties": {}}}}]
    message, usage = llm.message({"messages": [{"role": "user", "content": "Tìm Yamada"}],
                                  "tools": tools, "tool_choice": "auto"})
    assert received[0]["tools"] == tools, received[0].get("tools")
    assert received[0]["tool_choice"] == "auto", received[0].get("tool_choice")
    assert message["tool_calls"][0]["function"]["name"] == "search_reporters", message
    assert usage["completion_tokens"] == 7, usage


def test_forwards_chat_template_kwargs():
    """Client tắt phần suy nghĩ của model bằng khoá này, nên nó phải tới llama.cpp chứ không bị bỏ dọc đường."""
    global answer_body
    received.clear()
    answer_body = {"choices": [{"message": {"role": "assistant", "content": '{"a":1}'}}],
                   "usage": {"completion_tokens": 4}}
    kwargs = {"enable_thinking": False}
    text, usage = llm.content({"messages": [{"role": "user", "content": "Đọc tờ khai"}],
                               "chat_template_kwargs": kwargs})
    assert received[0]["chat_template_kwargs"] == kwargs, received[0].get("chat_template_kwargs")
    assert text == '{"a":1}', text


def test_forwards_stream_options():
    """Client đếm token bằng mẩu usage cuối luồng, mà llama.cpp chỉ gửi mẩu ấy khi nhận được stream_options."""
    received.clear()
    body = {"messages": [{"role": "user", "content": "Chào"}], "stream": True,
            "stream_options": {"include_usage": True}}
    list(llm.stream(body, "trat-chat"))
    assert received[0]["stream_options"] == {"include_usage": True}, received[0].get("stream_options")


def test_renames_the_model_in_every_chunk_of_the_stream():
    """Client đọc tên model trong từng mẩu SSE, nên mẩu nào cũng phải mang tên của Trát chứ không phải tên tệp GGUF."""
    mau = llm._rename(b'data: {"model":"gemma","choices":[{"delta":{"content":"Co"}}]}\n', "trat-chat")
    assert json.loads(mau[6:])["model"] == "trat-chat", mau
    assert json.loads(mau[6:])["choices"][0]["delta"]["content"] == "Co"
    # dòng [DONE] và dòng trống không phải JSON nên giữ nguyên
    assert llm._rename(b"data: [DONE]\n", "trat-chat") == b"data: [DONE]\n"
    assert llm._rename(b"\n", "trat-chat") == b"\n"
    # mẩu không có trường model thì cũng giữ nguyên, không thêm trường mới
    assert llm._rename(b'data: {"id":"x"}\n', "trat-chat") == b'data: {"id":"x"}\n'


def test_puts_the_rules_into_the_first_question():
    """Client để lời nhắc hệ thống ở tin riêng thì Gemma hay bỏ qua công cụ, nên Trát ghép nó vào câu hỏi đầu tiên."""
    asked = [{"role": "system", "content": "Luật."}, {"role": "user", "content": "Câu 1"},
             {"role": "assistant", "content": "Đáp"}, {"role": "user", "content": "Câu 2"}]
    merged = llm.merge_system(asked)
    assert [m["role"] for m in merged] == ["user", "assistant", "user"]
    assert merged[0]["content"] == "Luật.\n\nCâu 1" and merged[2]["content"] == "Câu 2"
    assert asked[1]["content"] == "Câu 1"  # không sửa danh sách của nơi gọi
    parts = llm.merge_system([{"role": "system", "content": [{"type": "text", "text": "Luật."}]},
                              {"role": "user", "content": [{"type": "text", "text": "Câu 1"}]}])
    assert "".join(p["text"] for p in parts[0]["content"]) == "Luật.\n\nCâu 1"
    for same in ([], asked[1:], asked[:1]):
        assert llm.merge_system(same) == same
    # chỉ trat-chat mới ghép; trat-form chuyển nguyên
    assert llm._payload({"model": "trat-chat", "messages": asked})["messages"] == merged
    assert llm._payload({"model": "trat-form", "messages": asked})["messages"] == asked


def test_notices_an_answer_that_repeats_itself():
    part = "giấy phép hoạt động báo chí: Không có, đoàn công tác: Không có, hạn thẻ cư trú: Không có, "
    assert llm.looping("Phóng viên A, " + part * 2) and not llm.looping("Phóng viên A, " + part)
    short = "đoàn công tác: Không có, "
    assert llm.looping(short * 3) and not llm.looping("x" + short * 2)
    rows = "".join(f"* Nguyễn Văn {c} (Phóng viên không thường trú, NHK – NIPPON HOSO KYOKAI) [Nguyễn Văn {c}](/phong-vien/{i})\n"
                   for i, c in enumerate("ABCDEFGH", 10))
    assert not any(llm.looping(rows[:n]) for n in range(len(rows)))  # danh sách thật thì không bị cắt
    assert not llm.looping("| " + "--- | " * 40)


def test_stops_the_stream_when_the_answer_loops():
    """Máy chủ giả gửi mãi một đoạn; luồng tới client phải dừng sau hai lần, có finish_reason và [DONE]."""
    part = "giấy phép hoạt động báo chí: Không có, đoàn công tác: Không có, hạn thẻ cư trú: Không có, "

    class Endless(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["content-length"]))
            self.send_response(200)
            self.end_headers()
            try:
                for _ in range(5000):
                    chunk = {"model": "gemma", "choices": [{"index": 0, "delta": {"content": part}}]}
                    self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            except OSError:
                pass

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Endless)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    before, llm.URL = llm.URL, f"http://127.0.0.1:{server.server_port}"
    try:
        lines = b"".join(llm.stream({"model": "trat-chat", "messages": []}, "trat-chat")).decode().split("\n\n")
    finally:
        llm.URL = before
        server.shutdown()
    assert sum(part in json.loads(x[6:])["choices"][0]["delta"].get("content", "") for x in lines[:-2]) == 1, lines
    assert json.loads(lines[-3][6:])["choices"][0]["finish_reason"] == "stop" and lines[-2] == "data: [DONE]"


def test_primes_with_the_tools_and_rules_of_the_last_chat():
    """Đọc trước chỉ dùng mô tả công cụ và lời nhắc hệ thống, không giữ câu hỏi của người dùng."""
    global answer_code, answer_body
    import tempfile
    from pathlib import Path
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "tools.json"
        assert llm.prime(path) is False  # chưa ai trò chuyện
        tools = [{"type": "function", "function": {"name": "tra_cuu"}}]
        llm.remember(tools, [{"role": "system", "content": "Luật."}, {"role": "user", "content": "chuyện riêng"}], path)
        assert json.loads(path.read_text(encoding="utf-8")) == {"tools": tools, "system": "Luật."}
        answer_code, answer_body = 200, {"choices": [{"message": {"content": ""}}]}
        assert llm.prime(path) is True
        assert received[-1]["tools"] == tools and received[-1]["max_tokens"] == 1, received[-1]
        assert received[-1]["messages"] == [{"role": "user", "content": "Luật.\n\n."}], received[-1]
        path.write_text(json.dumps(tools), encoding="utf-8")  # tệp của bản trước chỉ có mô tả công cụ
        assert llm.prime(path) is True and received[-1]["messages"] == [{"role": "user", "content": "."}]


def main() -> None:
    server = start()
    try:
        tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
        for test in tests:
            test()
            print("OK", test.__name__)
        print(f"{len(tests)}/{len(tests)} test qua")
    finally:
        server.shutdown()


if __name__ == "__main__":
    main()
