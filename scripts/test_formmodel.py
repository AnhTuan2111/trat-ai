"""Test cho server/formmodel.py (issue #58): tác vụ trat-form chuyển tiếp gì sang llama.cpp, lấy gì về, báo lỗi ra sao.

Không gọi model thật: một máy chủ HTTP nhỏ đứng thay llama.cpp, ghi lại request nó nhận được.
Chạy: python -m scripts.test_formmodel
"""
import json
import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, HTTPServer

from server import formmodel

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
    formmodel.URL = f"http://127.0.0.1:{server.server_port}"
    return server


def test_forwards_messages_and_schema():
    """Khuôn JSON client gửi phải tới llama.cpp nguyên vẹn, vì chính nó dựng grammar ép model trả đúng khuôn."""
    global answer_body
    received.clear()
    schema = {"type": "object", "properties": {"pressAgency": {"type": ["string", "null"]}}}
    answer_body = {"choices": [{"message": {"content": '{"pressAgency": "Reuters"}'}}],
                   "usage": {"prompt_tokens": 120, "completion_tokens": 8, "total_tokens": 128}}
    text, usage = formmodel.content({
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
    formmodel.content({"messages": [], "temperature": 0.7})
    assert received[0]["temperature"] == 0.7, received[0]["temperature"]


def test_turns_an_error_from_llama_into_LlmError():
    """llama.cpp trả mã lỗi thì provider cần biết để đổi thành 502, không để nguyên lỗi HTTP lên client."""
    global answer_code, answer_body
    answer_code, answer_body = 400, {"error": {"message": "context quá dài"}}
    try:
        formmodel.content({"messages": []})
    except formmodel.LlmError as e:
        assert "400" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")
    finally:
        answer_code = 200


def test_says_where_it_called_when_nothing_answers():
    """Chưa dựng máy chủ llama.cpp thì lỗi phải nói rõ địa chỉ đã gọi, để người đọc log biết sửa TRAT_LLM_URL."""
    old = formmodel.URL
    formmodel.URL = "http://127.0.0.1:1"
    try:
        formmodel.content({"messages": []})
    except formmodel.LlmError as e:
        assert "127.0.0.1:1" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")
    finally:
        formmodel.URL = old


def test_complains_when_the_answer_has_no_choices():
    global answer_body
    answer_body = {"usage": {}}
    try:
        formmodel.content({"messages": []})
    except formmodel.LlmError as e:
        assert "choices" in str(e), str(e)
    else:
        raise AssertionError("đáng lẽ phải báo LlmError")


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
