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

`points()` tách ý chính thành từng ý, Gemma viết mỗi ý một đoạn, và `faithful()` so từng đoạn với ý gốc: thiếu một
ngày, một con số, một tên riêng, hay nhắc tới cơ quan mà ý ấy không nói thì bỏ đoạn đó, dùng luôn câu của người soạn. Trước khi có
bước này, bản nháp dài hay giao nhầm việc của cơ quan này cho cơ quan kia. Câu mở và dàn ý do mã dựng
(`opening()`), không bắt model viết. Chỉ khi người soạn không đưa ý chính nào thì model mới viết cả bài theo trích yếu.

server/provider.py gọi `request()` để dựng lời gọi llama.cpp rồi `finish()` để đọc kết quả.
"""
import json
import re

REFERENCE_CHARS = 1500
LENGTH = {"SHORT": "1-2 đoạn", "MEDIUM": "3-4 đoạn", "FULL": "5-7 đoạn"}
MAX_TOKENS = {"SHORT": 350, "MEDIUM": 480, "FULL": 560}

PROMPT = ("Gợi ý nội dung phần thân cho văn bản đi đang soạn. Chỉ viết phần thân: không viết quốc hiệu, tiêu ngữ, tên "
          "cơ quan, số ký hiệu, ngày tháng, \"Kính gửi\", nơi nhận, chức vụ, chữ ký. Văn phong hành chính theo Nghị định "
          "30/2020/NĐ-CP: rõ ràng, ngắn gọn; bố cục căn cứ hay lý do, nội dung chính, đề nghị hay tổ chức thực hiện.\n"
          "Ý chính là toàn bộ thông tin được dùng. Phần thân phải nêu đủ từng ý theo thứ tự đó, chép nguyên tên người kèm "
          "chức vụ, tên cơ quan, số liệu, số hiệu, ngày, hạn. Ai làm việc gì, gửi cho ai thì giữ như ý chính viết, không đổi "
          "cơ quan này sang cơ quan khác; việc đã đề nghị nơi khác làm thì cơ quan soạn không nhận về mình. Không thêm "
          "căn cứ, nguyên nhân, thiệt hại, đánh giá, nhiệm vụ mà ý chính không "
          "nêu; muốn dài hơn thì diễn đạt kỹ các ý đã có.\n"
          "Trích yếu, ý chính đã có thông tin nào thì viết thẳng ra. Chỉ khi câu văn bắt buộc cần một thông tin chưa có mới "
          "để ô trống trong ngoặc vuông, như [số văn bản]. Học cách diễn đạt từ văn bản tham khảo, không chép nội dung, số "
          "liệu, tên, ngày của văn bản đó. Cơ quan soạn là cơ quan ghi ở dòng Cơ quan, gọi thẳng tên đó. Độ dài: {length}. "
          "Trả JSON: outline là dàn ý 3-6 mục, body là phần thân, các đoạn cách nhau một dòng trống.")
SCHEMA = {"type": "object", "properties": {
    "outline": {"type": "array", "minItems": 3, "maxItems": 6, "items": {"type": "string"}},
    "body": {"type": "string"}}, "required": ["outline", "body"]}


POINT_PROMPT = (
    "Viết các đoạn trong phần thân một văn bản hành chính từ các ý đã đánh số dưới đây. Trả JSON: points là mảng gồm {count} đoạn, đoạn "
    "thứ n viết lại ý thứ n thành câu văn hành chính trọn vẹn, {length}.\nMỗi đoạn chỉ nói về ý của nó: giữ nguyên tên người, chức vụ, tên cơ quan, con số, ngày, hạn; ai làm thì vẫn là "
    "người đó làm; không thêm cơ quan, nhiệm vụ, số liệu, đánh giá. Ý không ghi ai làm thì đừng tự gán cho cơ quan nào. Không viết quốc "
    "hiệu, số ký hiệu, \"Kính gửi\", nơi nhận, chữ ký.")
POINT_LENGTH = {"SHORT": "mỗi đoạn một câu ngắn", "MEDIUM": "mỗi đoạn một câu", "FULL": "mỗi đoạn một hai câu"}
ABBREVIATION = re.compile(r"\b(?:TP|TS|PGS|GS|ThS|KTS|Ths|BS|LS|Q|P|H|TX|TT|St|Mr|Ms|Dr|KT|TM|TL|TUQ|No|Tr)\.$")
LEAD = re.compile(r"^((?:Truyền đạt (?:ý kiến|chỉ đạo) (?:của )?|Kết luận của |Ý kiến (?:chỉ đạo )?của |Thông báo kết luận của |Trả lời )?[^:;.]{3,90}?"
                  r"(?: (?:yêu cầu|kết luận|chỉ đạo|giao|có ý kiến|đồng ý))?):\s+(?=\S)")


def points(purpose: str) -> tuple[str, list[str]]:
    """Câu dẫn ("Phó Thủ tướng Trần Hồng Hà") và từng ý trong ý chính, tách ở dấu chấm phẩy, dấu chấm hết câu và xuống dòng."""
    text = " ".join((purpose or "").replace("\n", " ; ").split())
    lead = LEAD.match(text)
    head = lead[1].strip() if lead else ""
    text = text[lead.end():] if lead else text
    out, start = [], 0
    for m in re.finditer(r"\s*;\s*|(?<=[.!?])\s+(?=[A-ZĐÂÁÀẢÃẠĂẮẰẲẴẶẤẦẨẪẬÉÈẺẼẸÊẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÚÙỦŨỤƯỨỪỬỮỰÝỲỶỸỴ0-9])", text):
        if ABBREVIATION.search(text[start:m.start()]):
            continue
        out.append(text[start:m.start()])
        start = m.end()
    out.append(text[start:])
    out = [re.sub(r"^(?:\d+[.)]|[a-zđ]\)|[-+•])\s*", "", p).strip(" .;") for p in out]
    return head, [p for p in out if re.search(r"\w", p)]


def _days(text: str) -> set[tuple[int, ...]]:
    found = set()
    for d, m, y in re.findall(r"(\d{1,2})\s*(?:/|\s+tháng\s+)\s*(\d{1,2})(?:\s*(?:/|\s+năm\s+)\s*(\d{4}))?", text):
        found.add((int(d), int(m)))
        if y:
            found.add((int(y),))
    return found


NAME = re.compile(r"\b[A-ZĐÂÁÀẢÃẠĂẮẰẲẴẶẤẦẨẪẬÉÈẺẼẸÊẾỀỂỄỆÍÌỈĨỊÓÒỎÕỌÔỐỒỔỖỘƠỚỜỞỠỢÚÙỦŨỤƯỨỪỬỮỰÝỲỶỸỴ][\w\-]*")
KEEP = 8  # ý không quá chừng này chữ thì giữ nguyên câu của người soạn, không đưa cho model
SHORT_FORM = {"ubnd": "uy ban nhan dan", "hdnd": "hoi dong nhan dan", "nhnn": "ngan hang nha nuoc", "vpcp": "van phong chinh phu", "ktnn": "kiem toan nha nuoc"}


def _plain(text: str) -> str:
    import unicodedata
    folded = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    folded = " ".join(re.sub(r"[^\w/]", " ", "".join(c for c in folded if not unicodedata.combining(c))).split())
    for short, full in SHORT_FORM.items():
        folded = re.sub(rf"\b{short}\b", full, folded)
    return folded


def faithful(paragraph: str, point: str, allowed: str) -> bool:
    """Đoạn văn giữ đủ dữ kiện của ý gốc và không nhắc tới cơ quan, con số nào ngoài ý ấy và phần allowed (trích yếu, tên cơ quan)."""
    got, want, around = _plain(paragraph), _plain(point), _plain(allowed)
    if not _days(point) <= _days(paragraph) or not _days(paragraph) <= _days(point) | _days(allowed):
        return False
    digits = lambda t: set(re.findall(r"\d+", re.sub(r"(?<=\d)[.,](?=\d{3})", "", t)))
    days = {str(x) for d in _days(point) | _days(allowed) for x in d} | {f"{x:02d}" for d in _days(point) | _days(allowed) for x in d}
    if not digits(point) - days <= digits(paragraph) or digits(paragraph) - days - digits(point) - digits(allowed):
        return False
    names = {_plain(w) for w in NAME.findall(point)[1:]}  # chữ đầu câu viết hoa chưa chắc là tên
    if any(f" {n} " not in f" {got} " for n in names):
        return False
    if any(len(re.findall(rf"\b{w}\b", paragraph.lower())) > len(re.findall(rf"\b{w}\b", point.lower())) for w in ("đã", "không", "chưa", "chỉ")):
        return False  # "báo cáo tình hình" thành "đã báo cáo tình hình" là đổi việc phải làm thành việc làm rồi
    for m in FACT.finditer(paragraph):
        fact = _plain(re.sub(r" và$", "", m.group()))
        if not fact[:1].isdigit() and f" {fact} " not in f" {want} " and f" {fact} " not in f" {around} ":
            return False
    return True


def sentence(text: str) -> str:
    text = text.strip()
    return text[:1].upper() + text[1:] + ("" if text[-1:] in ".!?:" else ".")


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
    """Thân lời gọi llama.cpp; None khi người soạn chưa đưa trích yếu lẫn ý chính, rỗng khi không cần gọi model."""
    abstract = (data.get("abstract") or "").strip()
    purpose = (data.get("purpose") or "").strip()
    if not abstract and not purpose:
        return None
    length = data.get("length") if data.get("length") in LENGTH else "MEDIUM"
    head, parts = points(purpose)
    if parts:
        long = [p for p in parts if len(p.split()) > KEEP]
        if not long:
            return {}  # mọi ý đều ngắn, finish() ghép luôn
        listed = "\n".join(f"{i}. {p}" for i, p in enumerate(long, 1))
        user = (POINT_PROMPT.format(count=len(long), length=POINT_LENGTH[length]) +
                f"\n\nLoại văn bản: {data.get('docType') or 'Công văn'}\nCơ quan soạn: {data.get('orgName') or ''}\nTrích yếu: {abstract}\n"
                + (f"Theo ý kiến, chỉ đạo của: {head}\n" if head else "") + f"Các ý:\n{listed}")
        schema = {"type": "object", "required": ["points"], "properties": {
            "points": {"type": "array", "minItems": len(long), "maxItems": len(long), "items": {"type": "string"}}}}
        return {"messages": [{"role": "user", "content": user}], "temperature": 0, "max_tokens": MAX_TOKENS[length] + 60,
                "response_format": {"type": "json_schema", "json_schema": {"name": "draft", "schema": schema}},
                "chat_template_kwargs": {"enable_thinking": False}}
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


# tên cơ quan và con số trong một đoạn, để biết đoạn ấy lấy từ đâu
FACT = re.compile(r"(?:Bộ|Sở|Cục|Vụ|Hội|Đoàn|Ban|Tổng cục|Tổng công ty|Tập đoàn|Ủy ban nhân dân|UBND|Hiệp hội|Công ty)"
                  r"(?: (?:[A-ZĐ][\w.]*|và|nhân dân|tỉnh|thành phố))+|\d+(?:[/.,-]\w+)*", re.UNICODE)


def copied(paragraph: str, data: dict) -> bool:
    """Đoạn chép từ văn bản tham khảo: có tên cơ quan hay con số mà văn bản tham khảo có, còn trích yếu, ý chính, nơi nhận,
    tên cơ quan soạn thì không. Lời nhắc đã dặn, nhưng khi ý chính ngắn Gemma vẫn lấy việc của văn bản kia cho đủ dài."""
    refs = " ".join(str(r.get("text") or "") for r in (data.get("references") or [])[:1]).lower()
    known = " ".join(str(x) for x in (data.get("purpose"), data.get("abstract"), data.get("orgName"), data.get("docType"),
                                      *(data.get("recipients") or []))).lower()
    facts = [re.sub(r" và$", "", m.group()).lower() for m in FACT.finditer(paragraph)]
    return any(len(f) > 3 and f in refs and f not in known for f in facts)


def tidy(body: str, data: dict) -> str:
    """Điền ô trống model để mà giá trị đã có, bỏ đoạn chỉ gồm một ô trống, đoạn chép từ văn bản tham khảo và phần Nơi nhận.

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
    body = re.split(r"\n\s*Nơi nhận\s*:", body)[0]  # hệ thống tự ghép nơi nhận
    paras = [p.strip() for p in re.split(r"\n\s*\n", body)]
    own = [p for p in paras if not copied(p, data)]
    paras = own or paras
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
        out = json.loads(raw or "{}")
    except ValueError:
        out = salvage(raw)
    head, parts = points(data.get("purpose") or "")
    if parts:
        return _join(data, out, head, parts, raw)
    outline = [str(x).strip() for x in out.get("outline") or [] if str(x).strip()]
    return {"outline": outline[:6], "body": tidy(str(out.get("body") or ""), data)}


def opening(data: dict, head: str) -> str:
    """Câu mở theo loại văn bản. Dựng bằng mã vì model hay viết sai vai: văn bản truyền đạt ý kiến lại mở bằng "đề xuất các nội dung sau"."""
    org, abstract = data.get("orgName") or "Cơ quan", " ".join((data.get("abstract") or "").split()).strip(" .")
    kind = (data.get("docType") or "Công văn").lower()
    about = re.sub(r"^(?:V/v|Về việc|Về)\s*:?\s+", "", abstract, flags=re.I)
    # "V/v Đề án ..." đi với danh từ thì viết "về đề án", đi với động từ mới viết "về việc tổ chức"
    noun = re.match(r"(?:đề án|dự án|vụ|kết quả|phương án|tình hình|kế hoạch|chương trình|kiến nghị|công tác|chính sách|dự thảo|hồ sơ|một số|các|những)\b", about, re.I)
    of = ("về việc " if re.match(r"(?:V/v|Về việc)\b", abstract, re.I) and not noun else "về ") + about[:1].lower() + about[1:] if about else ""
    if about[:2].isupper() or re.match(r"[A-ZĐ][\wà-ỹ]* [A-ZĐ]", about):
        of = of.replace(about[:1].lower() + about[1:], about)  # mở bằng tên riêng hay chữ viết tắt thì giữ chữ hoa
    who = re.sub(r"^(?:Truyền đạt (?:ý kiến|chỉ đạo) (?:của )?|(?:Thông báo )?[Kk]ết luận của |Ý kiến (?:chỉ đạo )?của )", "", head)
    who = re.sub(r" (?:yêu cầu|kết luận|chỉ đạo|giao|có ý kiến|đồng ý)$", "", who)
    to = str((data.get("recipients") or [""])[0])
    if not of:
        return ""
    if who.lower().startswith("trả lời "):
        return f"{org} trả lời {who[8:]} {of} như sau:"
    if re.match(r"(?:Kết luận|Ý kiến) ", abstract):
        return f"{org} thông báo {abstract[:1].lower() + abstract[1:]} như sau:"
    if who:
        return f"{org} truyền đạt ý kiến của {who} {of} như sau:"
    if kind == "tờ trình":
        return f"{org} kính trình {to or '[nơi nhận]'} {of} như sau:"
    if kind == "báo cáo":
        return f"{org} báo cáo {of} như sau:"
    if kind == "thông báo":
        return f"{org} thông báo {of} như sau:"
    return f"{of[:1].upper() + of[1:]}, {org} có ý kiến như sau:"


def _join(data: dict, out: dict, head: str, parts: list[str], raw: str) -> dict:
    """Ghép câu mở và từng đoạn; đoạn không khớp ý gốc, hay chưa kịp viết vì hết token, thì dùng câu của người soạn."""
    written = out.get("points")
    if not isinstance(written, list):
        m = re.search(r'"points"\s*:\s*\[(.*)', raw, re.S)
        written = [json.loads(f'"{x}"') for x in re.findall(r'"((?:[^"\\]|\\.)*)"', m[1])] if m else []
    ready = iter(written)
    body: list[str] = []
    short = False
    for part in parts:
        plain = re.sub(r"\blo (?=\w)", "phụ trách ", part)  # "Bộ Công Thương lo gian hàng": chữ nói, không dùng trong văn bản
        if len(part.split()) <= KEEP:
            # ý ngắn mà nói tiếp ý trước (mở bằng chữ thường, không có cơ quan riêng) thì đi chung đoạn, để bản nháp khỏi vụn
            if body and (plain[:1].islower() or len(part.split()) <= 4):
                body[-1] += " " + sentence(plain)
            else:
                body.append(sentence(plain))
                short = len(body) == 1 and len(part.split()) <= 6  # ý đầu chỉ vài chữ thì chờ ý sau vào chung đoạn
            continue
        text = " ".join(str(next(ready, "")).split())
        text = sentence(text if text and faithful(text, part, data.get("orgName") or "") else plain)
        if short:
            body[-1] += " " + text
            short = False
        else:
            body.append(text)
    first = opening(data, head)
    short = lambda text: text if len(text) <= 100 else text[:text.rfind(" ", 0, 100)].rstrip(" ,;:") + "..."  # không cắt giữa chữ
    outline = (["Mở đầu: " + short(first).rstrip(" :") if first else "Mở đầu"] + [short(p) for p in parts])[:6]
    return {"outline": outline, "body": "\n\n".join(([first] if first else []) + body)}
