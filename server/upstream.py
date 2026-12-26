"""Mượn model của một máy chủ Trát khác, cho máy không đủ RAM nạp cả mười hai model (laptop lúc sửa giao diện chẳng hạn).

    TRAT_UPSTREAM_URL      địa chỉ /v1 của Trát kia, ví dụ http://10.0.0.5:8000/v1
    TRAT_UPSTREAM_KEY      API key của Trát kia
    TRAT_UPSTREAM_HOST     tên miền gửi trong header Host, khi gọi thẳng vào địa chỉ của ingress
    TRAT_UPSTREAM_MODELS   các model mượn, cách nhau dấu phẩy; để trống thì mượn mọi model trừ trat-ocr, trat-sign-layout và trat-search:
                           hai model đầu phải chạy tại chỗ vì trang Chạy thử cần khung từng dòng chữ, trat-search là luật nên không cần mượn

Không đặt TRAT_UPSTREAM_URL thì mọi model chạy tại chỗ như bình thường.
"""
import json
import os
import urllib.error
import urllib.request

HERE = {"trat-ocr", "trat-sign-layout", "trat-search"}
TIMEOUT = 600


class UpstreamError(Exception):
    pass


def enabled(model: str) -> bool:
    if not os.environ.get("TRAT_UPSTREAM_URL", "").strip():
        return False
    chosen = [m.strip() for m in os.environ.get("TRAT_UPSTREAM_MODELS", "").split(",") if m.strip()]
    return model in chosen if chosen else model not in HERE


def ask(body: dict) -> dict:
    """Gửi nguyên thân request sang Trát kia, trả nguyên response."""
    headers = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ.get("TRAT_UPSTREAM_KEY", "")}
    if os.environ.get("TRAT_UPSTREAM_HOST"):
        headers["Host"] = os.environ["TRAT_UPSTREAM_HOST"]
    request = urllib.request.Request(os.environ["TRAT_UPSTREAM_URL"].rstrip("/") + "/chat/completions",
                                     json.dumps(body, ensure_ascii=False).encode("utf-8"), headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as answer:
            return json.load(answer)
    except urllib.error.HTTPError as e:
        raise UpstreamError(f"Trát cho mượn model trả {e.code}: {e.read()[:300].decode('utf-8', 'replace')}") from e
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise UpstreamError(f"không gọi được Trát cho mượn model: {e}") from e


def content(body: dict) -> str:
    return ask(body)["choices"][0]["message"].get("content") or ""
