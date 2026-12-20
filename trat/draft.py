"""Gợi ý dàn ý và phần thân văn bản đi cho tác vụ trat-draft.

Hệ thống gửi loại văn bản, trích yếu, ý chính người soạn đưa, độ dài (SHORT, MEDIUM, FULL), tên cơ quan, nơi nhận và
vài văn bản tham khảo đã phát hành, mỗi bản tới 4.000 ký tự, rồi chờ 60 giây. Gemma 4 E2B trên CPU của cụm viết khoảng
10 token một giây, nên:

- chỉ đưa văn bản tham khảo đầu tiên, bỏ quốc hiệu, số, "Kính gửi", cắt còn REFERENCE_CHARS ký tự: đủ để model học bố
  cục, câu chữ hành chính mà lời nhắc vẫn dưới 1.000 token;
- số token tối đa theo độ dài, FULL không quá 560 token, để cả lượt gọi xong trong khoảng 60 giây. Đo trên tám công văn
  của Văn phòng Chính phủ, bản FULL dài nhất là 511 token;
- model hay để thông tin đã có trong ý chính (hạn, tên cơ quan soạn) trong ngoặc vuông kèm chữ "ví dụ"; `tidy()` điền
  thẳng giá trị ấy và bỏ đoạn chỉ có một ô trống.

server/provider.py gọi `request()` để dựng lời gọi llama.cpp rồi `finish()` để đọc kết quả.
"""
import json
import re

REFERENCE_CHARS = 1500
LENGTH = {"SHORT": "1-2 đoạn", "MEDIUM": "3-4 đoạn", "FULL": "5-7 đoạn"}
MAX_TOKENS = {"SHORT": 350, "MEDIUM": 480, "FULL": 560}

PROMPT = ("Gợi ý nội dung phần thân cho văn bản đi đang soạn. Chỉ viết phần thân: không viết quốc hiệu, tiêu ngữ, tên "
          "cơ quan, số ký hiệu, ngày tháng, \"Kính gửi\", nơi nhận, chức vụ, chữ ký. Văn phong hành chính theo Nghị định "
          "30/2020/NĐ-CP: rõ ràng, ngắn gọn; bố cục căn cứ hay lý do, nội dung chính, đề nghị hay tổ chức thực hiện. Học "
          "cách diễn đạt từ văn bản tham khảo nhưng không chép số liệu, tên, ngày riêng của văn bản đó. Thông tin người "
          "soạn phải tự điền mà ý chính chưa có thì để trong ngoặc vuông, chỉ ghi tên thông tin, không ghi giá trị ví dụ: "
          "[số văn bản], [ngày báo cáo]. Thông tin đã có trong trích yếu hay ý chính thì viết thẳng ra. Cơ quan soạn là "
          "cơ quan ghi ở dòng Cơ quan, gọi thẳng tên đó. Độ dài: {length}. Trả JSON: outline là dàn ý 3-6 mục, body là "
          "phần thân, các đoạn cách nhau một dòng trống.")
SCHEMA = {"type": "object", "properties": {
    "outline": {"type": "array", "minItems": 3, "maxItems": 6, "items": {"type": "string"}},
    "body": {"type": "string"}}, "required": ["outline", "body"]}


def body_of(text: str) -> str:
    """Phần thân của văn bản tham khảo: sau dòng "Kính gửi" và danh sách nơi gửi; không có "Kính gửi" thì cả bài."""
    t = re.sub(r"[ \t]+", " ", text or "")
    m = re.search(r"Kính gửi:.*?\n(?=\s*(Xét|Về|Theo|Thực hiện|Căn cứ|Ngày|Bảo đảm|[A-ZĐ]))", t, re.S)
    lines = t[m.end() if m else 0:].split("\n")
    while lines and lines[0].strip().startswith("- "):
        lines.pop(0)
    out = "\n".join(lines).strip()
    cut = re.search(r"\n\s*Nơi nhận\s*:", out)
    return out[:cut.start()].strip() if cut else out


def request(data: dict) -> dict | None:
    """Thân lời gọi llama.cpp; None khi người soạn chưa đưa trích yếu lẫn ý chính."""
    abstract = (data.get("abstract") or "").strip()
    purpose = (data.get("purpose") or "").strip()
    if not abstract and not purpose:
        return None
    length = data.get("length") if data.get("length") in LENGTH else "MEDIUM"
    refs = [r for r in data.get("references") or [] if (r.get("text") or "").strip()]
    ref = ""
    if refs:
        r = refs[0]
        ref = (f"\n\nVăn bản tham khảo ({r.get('symbolNumber') or ''}, {r.get('abstract') or ''}):\n"
               f"{body_of(r['text'])[:REFERENCE_CHARS]}")
    recipients = ", ".join(str(x) for x in (data.get("recipients") or [])[:20])
    user = (PROMPT.format(length=LENGTH[length]) +
            f"\n\nLoại văn bản: {data.get('docType') or 'Công văn'}\nCơ quan: {data.get('orgName') or ''}\n"
            f"Trích yếu: {abstract}\nÝ chính người soạn đưa: {purpose}\nNơi nhận: {recipients}{ref}")
    return {"messages": [{"role": "user", "content": user}], "temperature": 0, "max_tokens": MAX_TOKENS[length],
            "response_format": {"type": "json_schema", "json_schema": {"name": "draft", "schema": SCHEMA}},
            "chat_template_kwargs": {"enable_thinking": False}}


def tidy(body: str, data: dict) -> str:
    """Điền ô trống model để mà giá trị đã có, bỏ đoạn chỉ gồm một ô trống.

    "[ngày cụ thể, ví dụ: 24/11/2026]" thành "24/11/2026" khi người soạn đã ghi ngày đó trong ý chính hay trích yếu;
    giá trị không có ở đó là model bịa, nên giữ nguyên ô để người soạn tự điền. "[cơ quan soạn thảo]" thành tên cơ quan.
    """
    known = f"{data.get('purpose') or ''} {data.get('abstract') or ''}"

    def known_value(m):
        v = m.group(1).strip()
        return v if v and v in known else m.group(0)

    body = re.sub(r"\[[^\]]*?ví dụ:?\s*([^\]]+)\]", known_value, body)
    body = re.sub(r"\[([^\]]+)\]", known_value, body)  # "[15/11/2026]" khi người soạn đã ghi ngày đó
    if data.get("orgName"):
        body = re.sub(r"\[(?:tên )?(?:cơ quan|đơn vị) (?:soạn thảo|ban hành|soạn)\]", data["orgName"], body, flags=re.I)
    paras = [p.strip() for p in re.split(r"\n\s*\n", body)]
    return "\n\n".join(p for p in paras if p and not re.fullmatch(r"\[[^\]]*\]\.?", p)
                       and not re.match(r"\[tên người soạn\]", p, re.I))


def salvage(raw: str) -> dict:
    """Đọc JSON bị cắt vì chạm max_tokens: lấy dàn ý đã xong và phần thân tới hết câu trọn cuối cùng."""
    outline = re.findall(r'"((?:[^"\\]|\\.)*)"', (re.search(r'"outline"\s*:\s*\[(.*?)(\]|$)', raw, re.S) or ["", ""])[1])
    m = re.search(r'"body"\s*:\s*"((?:[^"\\]|\\.)*)', raw, re.S)
    body = json.loads(f'"{m[1]}"') if m and not m[1].endswith("\\") else (m[1] if m else "")
    end = max(body.rfind("."), body.rfind(";"))
    return {"outline": [json.loads(f'"{o}"') for o in outline], "body": body[:end + 1] if end > 0 else body}


def finish(data: dict, raw: str) -> dict:
    """Kết quả theo khuôn Draft của hệ thống từ chữ model trả về."""
    try:
        out = json.loads(raw)
    except ValueError:
        out = salvage(raw)
    outline = [str(x).strip() for x in out.get("outline") or [] if str(x).strip()]
    return {"outline": outline[:6], "body": tidy(str(out.get("body") or ""), data)}
