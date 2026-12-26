"""Tóm tắt văn bản cho tác vụ trat-summary.

Hệ thống quản lý văn bản gửi loại, số ký hiệu, ngày, cơ quan ban hành, trích yếu và tới 40.000 ký tự nội dung, rồi chờ
60 giây. Gemma 4 E2B trên CPU của cụm viết khoảng 10 token một giây, nên để model viết cả bản tóm tắt lẫn danh sách việc
thì mất 30 tới hơn 100 giây, và đo trên 17 văn bản gắn tay nó còn bịa hay gán nhầm thời hạn. Vì thế việc chia ba phần:

1. Câu mở ("Công văn số ... ngày ... của ... về ...") dựng từ dữ liệu hệ thống gửi, không qua model.
2. Việc cần làm và thời hạn tách bằng luật (`actions`): văn bản chỉ đạo viết theo khuôn, mỗi việc là một mục "1.",
   "a)", "-" mở bằng cơ quan thực hiện, thời hạn đứng sau "trước ngày", "chậm nhất". Lời việc lấy nguyên chữ của văn
   bản, nên không bịa được.
3. Gemma chỉ viết một hai câu nội dung chính và vài ý chính, trên bản rút gọn của văn bản (đầu văn bản cộng các đoạn
   có lời giao việc), khoảng 150-210 token.

server/provider.py gọi `request()` để dựng lời gọi llama.cpp rồi `finish()` để ghép kết quả.
"""
import re
from datetime import date

SUMMARY_MAX = 600
KEYPOINTS_MAX = 5
ACTIONS_MAX = 8
CONTEXT_CHARS = 4000

DIRECTIVE = re.compile(r"\b(giao|yêu cầu|đề nghị|chủ trì|khẩn trương|hoàn thành|hoàn thiện|trình|báo cáo|chỉ đạo|"
                       r"triển khai|phối hợp|rà soát|ban hành|thực hiện|tổ chức|xử lý|trước ngày|chậm nhất|thời hạn)\b",
                       re.I)


def clean(text: str) -> str:
    """Bỏ khối chữ ký số đầu tệp và phần Nơi nhận; nối dòng bị ngắt giữa câu; gộp khoảng trắng.

    Dòng được nối vào dòng trước khi dòng trước dài hơn 40 ký tự, chưa kết thúc bằng dấu câu, và dòng sau không mở một
    mục mới ("1.", "a)", "-"). Không nối thì một câu giao việc bị ngắt dòng thành hai đoạn và luật tách việc mất nửa sau.
    """
    t = re.sub(r"[ \t]+", " ", text or "")
    t = re.sub(r"^(Người ký|Email|Cơ quan|Thời gian ký):.*$", "", t, flags=re.M)
    cut = re.search(r"\n\s*Nơi nhận\s*:", t)
    if cut:
        t = t[:cut.start()]
    t = re.sub(r"\n\s*_{3,}\s*", "\n", t)
    t = re.sub(r"\n\s*\d{1,2}\s*\n", "\n", t)  # số trang
    t = re.sub(r"\n\s*\n+", "\n", t)
    out: list[str] = []
    for line in (x.strip() for x in t.split("\n")):
        if out and out[-1] and line and len(out[-1]) > 40 and not re.search(r"[.;:!?]$", out[-1]) and \
                not re.match(r"^(\d+\.|[a-zđ]\)|- |\+ |•|[IVX]+\.)", line):
            out[-1] += " " + line
        else:
            out.append(line)
    return "\n".join(out).strip()


def doc_year(text: str) -> int | None:
    """Năm của văn bản, lấy ở dòng "ngày ... tháng ... năm ..." đầu tiên; dùng cho thời hạn không ghi năm."""
    m = re.search(r"ngày\s+\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+(\d{4})", text[:1500])
    return int(m[1]) if m else None


def doc_date(text: str) -> str | None:
    """Ngày của văn bản, yyyy-MM-dd, lấy cùng dòng với doc_year."""
    m = re.search(r"ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})\s+năm\s+(\d{4})", text[:1500])
    return _iso(m[3], m[2], m[1]) if m else None


def condense(text: str, budget: int = CONTEXT_CHARS) -> str:
    """Đầu văn bản tới hết đoạn mở, rồi các đoạn có lời giao việc hay thời hạn theo thứ tự gốc, tới khi đủ budget ký tự.

    Đoạn có thời hạn được giữ trước đoạn chỉ có động từ giao việc; đoạn kể bối cảnh, số liệu thì bỏ trước.
    """
    paras = [p.strip() for p in text.split("\n") if p.strip()]
    head, rest, size = [], [], 0
    for i, p in enumerate(paras):
        head.append(p)
        size += len(p)
        if size > 700 and len(p) > 150:
            rest = paras[i + 1:]
            break

    def score(p: str) -> int:
        return (2 if re.search(r"trước ngày|chậm nhất|thời hạn|trong tháng|trong quý", p, re.I) else 0) + \
            (1 if DIRECTIVE.search(p) else 0)

    keep = set()
    for i in sorted(range(len(rest)), key=lambda i: (-score(rest[i]), i)):
        if score(rest[i]) and size + len(rest[i]) <= budget:
            keep.add(i)
            size += len(rest[i])
    body = [rest[i] for i in sorted(keep)]
    return "\n".join(head + (["[...]"] if len(body) < len(rest) else []) + body)


# ---- việc cần làm, tách bằng luật

ACTOR = re.compile(
    r"^((?:Các đồng chí |Đồng chí )?(?:Bộ trưởng )?(?:các )?(?:Bộ|Ủy ban nhân dân|Uỷ ban nhân dân|UBND|Chủ tịch|Thủ trưởng|"
    r"Ban Chỉ đạo|Thường trực|Văn phòng|Ngân hàng Nhà nước|Ngân hàng|Tổng cục|Cục|Vụ|Chi nhánh|Đài|Tập đoàn|Viện|"
    r"Tổng công ty|Hội đồng|Kiểm toán|Thanh tra|Đảng ủy|Bí thư|Đề nghị|Giao|Yêu cầu|Các bộ|Các địa phương|"
    r"Các doanh nghiệp|Doanh nghiệp|Hiệp hội|Sở|Các Bộ|Các cơ quan|Các tỉnh|Các đơn vị|Các tổ chức|Tổ chức tín dụng)"
    r"[^:;.]{0,160}?)(?= (?:chủ trì|chỉ đạo|khẩn trương|tập trung|tiếp tục|theo dõi|phối hợp|hoàn thiện|rà soát|"
    r"thực hiện|tổ chức|bố trí|chịu trách nhiệm|nghiên cứu|xây dựng|thông báo|ban hành|trình|báo cáo|cử|kịp thời|"
    r"sẵn sàng|có trách nhiệm|chủ động|đôn đốc|hướng dẫn|xử lý|bảo đảm|triển khai|tham mưu|làm việc|đẩy nhanh|"
    r"tổng hợp|kính|xin|duy trì|phải|cần)|:|$)")
VERB = re.compile(r"\b(chủ trì|chỉ đạo|khẩn trương|hoàn thiện|rà soát|thực hiện|tổ chức|bố trí|nghiên cứu|xây dựng|"
                  r"thông báo|ban hành|trình|báo cáo|cử|theo dõi|đôn đốc|hướng dẫn|xử lý|triển khai|tham mưu|"
                  r"hoàn thành|gửi|tiếp thu|thăm hỏi|điều tra|di dời|khắc phục|tăng cường|đẩy mạnh)\b", re.I)
# phần giao việc bắt đầu sau những câu này; không thấy thì xét cả văn bản
START = re.compile(r"(có ý kiến( chỉ đạo)?( kết luận)? như sau|kết luận như sau|yêu cầu|điện)\s*:", re.I)
# đoạn khen ngợi, đánh giá, kể bối cảnh: có động từ giao việc nhưng không giao gì
SKIP = re.compile(r"^(\d+\.\s*)?(Ghi nhận|Đánh giá cao|Biểu dương|Bên cạnh|Thời gian qua|Tuy nhiên|Mặc dù)", re.I)
# "có hiệu lực trước ngày", "đến ngày" là mốc của việc khác, không phải hạn của việc được giao
DEADLINE = re.compile(
    r"(?<!hiệu lực )(?<!hiệu lực từ )(trước ngày|chậm nhất(?: trước)?(?: ngày)?|hoàn thành trước(?: ngày)?|"
    r"trình [^;.]{0,80}?trước ngày|(?<!hiệu lực )trước)\s+(?:\d{1,2}\s+giờ(?:\s+\d{1,2}\s+phút)?\s+)?(?:ngày\s+)?"
    r"(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s+năm\s+(\d{4}))?", re.I)
DEADLINE_SLASH = re.compile(r"(?<!hiệu lực )(?:trước(?: ngày)?|chậm nhất(?: ngày)?)\s+(\d{1,2})/(\d{1,2})/(\d{4})", re.I)
# "hoàn thành trong ngày 20 tháng 5 năm 2026", "gửi Bộ Tài chính chậm nhất vào ngày 23/5/2026". Phải có lời giao việc đứng
# trước, vì "diễn ra trong ngày 20 tháng 5" là ngày của sự kiện
DEADLINE_IN = re.compile(
    r"\b(?:hoàn thành|hoàn thiện|gửi|trình|báo cáo|cung cấp|xong|chậm nhất|muộn nhất)\b[^;.\n]{0,90}?"
    r"\b(?:trong|vào|là|đến|tới)\s+(?:hết\s+)?ngày\s+(\d{1,2})(?:/|\s+tháng\s+)(\d{1,2})(?:(?:/|\s+năm\s+)(\d{4}))?(?![\d/])", re.I)
# "trước ngày Quốc khánh 02/9/2025", "trước ngày 15/9": mốc có tên, hay thiếu năm
DEADLINE_NAMED = re.compile(r"(?<!hiệu lực )trước (?:ngày |dịp )(?:(?-i:[A-ZĐ])[^\d\n;.,]{2,40}\s+\(?)?"
                            r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\d/])", re.I)
# "Thủ tướng Chính phủ yêu cầu Bộ trưởng Bộ ... khẩn trương ...": lời giao việc nằm giữa đoạn viết liền
TOLD = re.compile(r"\b(?:yêu cầu|giao|đề nghị)\s+(?=(?-i:[A-ZĐUỦ]))", re.I)
MARK = re.compile(r"^\s*(?:\d+\.|[a-zđ]\)|-|\+|•)\s*")
# phần kết "Văn phòng Chính phủ thông báo để ... biết, thực hiện" không giao việc
CLOSING = re.compile(r"\n\s*(?:Văn phòng Chính phủ (?:kính |xin )?(?:thông báo|báo cáo)|Văn phòng Chính phủ theo dõi|"
                     r"(?:Trên đây là|Ngân hàng Nhà nước|[^\n]{0,40}) (?:thông báo|đề nghị) để [^\n]{0,80}biết)")


def _iso(y, m, d) -> str | None:
    try:
        return date(int(y), int(m), int(d)).isoformat()
    except ValueError:
        return None


def deadlines(text: str, year: int | None) -> list[str]:
    """Các thời hạn ghi trong một đoạn, yyyy-MM-dd, theo thứ tự xuất hiện; ngày thiếu năm lấy năm của văn bản."""
    found = [(m.start(2), m[4], m[3], m[2]) for m in DEADLINE.finditer(text)]
    for pattern in (DEADLINE_SLASH, DEADLINE_IN, DEADLINE_NAMED):
        found += [(m.start(1), m[3], m[2], m[1]) for m in pattern.finditer(text)]
    out = []
    for _, y, m, d in sorted(found, key=lambda x: x[0]):
        y = y or year
        s = _iso(y, m, d) if y else None
        if s and s not in out:
            out.append(s)
    return out


def shorten(text: str, limit: int = 170) -> str:
    """Lời việc gọn: bỏ ký hiệu mục, cắt ở dấu chấm phẩy hay dấu chấm cuối cùng trong khoảng 60 tới limit ký tự."""
    t = MARK.sub("", text).strip()
    if len(t) <= limit:
        return t.rstrip(".;:")
    cut = None
    for m in re.finditer(r"[;.]", t):
        if 60 <= m.start() <= limit:
            cut = m.start()
    if cut is None:
        sp = t.rfind(" ", 0, limit)
        return t[:sp if sp > 60 else limit].rstrip(",;: ") + "..."
    return t[:cut].rstrip(",;: ")


def told(paragraph: str, year: int | None) -> list[dict]:
    """Việc giao trong một đoạn viết liền: mỗi chỗ "yêu cầu", "giao", "đề nghị" đứng ngay trước tên cơ quan có động từ giao
    việc theo sau là một việc, dài tới chỗ giao kế tiếp hay hết câu."""
    starts = [m.end() for m in TOLD.finditer(paragraph)]
    items = []
    for at, following in zip(starts, starts[1:] + [len(paragraph)]):
        piece = re.split(r"(?<=[^\d\s][.])\s+(?=[A-ZĐ])", paragraph[at:following])[0]
        am = ACTOR.match(piece)
        if not am or not VERB.search(piece) or len(piece) < 40:
            continue
        piece = re.sub(r"[,;]?\s*(?:yêu cầu|giao|đề nghị)?\s*$", "", piece)
        who = re.sub(r"\s+(chủ trì|khẩn trương|tập trung).*$", "", am[1].strip(" ,")) or None
        items += [{"who": who, "text": shorten(piece), "deadline": d} for d in deadlines(piece, year) or [None]]
    return items


def actions(text: str, limit: int = ACTIONS_MAX) -> list[dict]:
    """Việc văn bản giao, mỗi việc {"who", "text", "deadline"}, tối đa limit việc.

    Mục con "a)", "-" không nêu cơ quan thì kế thừa cơ quan của mục cha. Đoạn không có cơ quan thực hiện và không mở
    bằng "Đề nghị", "Giao", "Yêu cầu", "Đồng ý", "Thống nhất" là đoạn kể bối cảnh, bỏ qua. Hệ thống giữ tối đa 8 việc,
    nên khi dư thì giữ trước mỗi thời hạn khác nhau một việc, rồi việc trùng hạn, rồi việc không hạn.
    """
    year, issued = doc_year(text), doc_date(text)
    m = START.search(text)
    body = text[m.end():] if m else text
    body = CLOSING.split(body)[0]
    top = sub = None
    items = []
    for p in (x.strip() for x in body.split("\n")):
        if not p:
            continue
        raw = MARK.sub("", p)
        am = ACTOR.match(raw)
        actor = None
        if am and not raw.lower().startswith(("đối với", "về ")):
            actor = re.sub(r"^(Đề nghị|Giao|Yêu cầu)\s+", "", am[1]).strip(" ,")
            actor = re.sub(r"\s+(chủ trì|khẩn trương|tập trung).*$", "", actor) or None
        if re.match(r"^\s*\d+\.", p):
            top, sub = actor, None
        elif re.match(r"^\s*[a-zđ]\)", p):
            sub = actor
        if SKIP.match(raw) or not VERB.search(raw) or len(raw) < 40:
            continue
        who = actor or sub or top
        if who is None and not re.match(r"^(Đề nghị|Giao|Yêu cầu|Đồng ý|Thống nhất)", raw):
            # đoạn viết liền: lấy các chỗ "yêu cầu Bộ ..."; không có mà đoạn ghi hạn còn ở phía trước thì vẫn giữ, để trống cơ
            # quan, vì bỏ sót một thời hạn tệ hơn thiếu tên người làm
            late = [d for d in deadlines(raw, year) if issued is None or d >= issued]
            items += told(raw, year) or [{"who": None, "text": shorten(raw), "deadline": d} for d in late]
            continue
        if raw.endswith(":") and actor:
            continue  # dòng mở một nhóm, việc nằm ở các mục con
        found = deadlines(raw, year)
        text_ = shorten(raw)
        for k, d in enumerate(found or [None]):
            items.append({"who": who, "text": text_, "deadline": d})
    seen, dated, first, dup, rest = set(), set(), [], [], []
    for it in items:
        key = (it["text"][:60], it["deadline"])
        if key in seen:
            continue
        seen.add(key)
        if it["deadline"] and it["deadline"] not in dated:
            dated.add(it["deadline"])
            first.append(it)
        elif it["deadline"]:
            dup.append(it)
        else:
            rest.append(it)
    order = {id(x): i for i, x in enumerate(items)}
    kept = (first + dup + rest)[:limit]
    return sorted(kept, key=lambda x: (x["deadline"] is None, order[id(x)]))


# ---- phần model viết

PROMPT = ("Tóm tắt văn bản hành chính dưới đây để lãnh đạo đọc nhanh. Câu mở đầu (loại, số, ngày, cơ quan, trích yếu) "
          "đã có sẵn, đừng viết lại. Trả JSON:\n"
          "- summary: 1-2 câu ngắn nêu nội dung chính: ai có ý kiến hay kết luận (Thủ tướng, Phó Thủ tướng...), "
          "quyết định gì, giao ai làm việc gì. Văn phòng Chính phủ thường chỉ truyền đạt ý kiến của lãnh đạo Chính phủ; "
          "việc nêu sau chữ \"V/v\" là việc được bàn, không phải việc cơ quan ban hành tự làm.\n"
          "- keyPoints: 3-4 ý chính, mỗi ý một câu dưới 20 chữ, theo thứ tự quan trọng; ý nào giao việc thì nêu đúng cơ "
          "quan được giao như trong văn bản.\n"
          "Viết gọn, không chép nguyên câu dài, không nêu lời khen ngợi, không tự viết tắt tên cơ quan. Tên cơ quan, số "
          "liệu, số hiệu, ngày tháng, địa danh chép đúng như trong văn bản; không thêm chi tiết văn bản không nói.")
SCHEMA = {"type": "object", "properties": {
    "summary": {"type": "string"},
    "keyPoints": {"type": "array", "minItems": 1, "maxItems": 4, "items": {"type": "string"}}},
    "required": ["summary", "keyPoints"]}
# Không đặt maxLength: llama.cpp cắt chuỗi giữa chữ khi chạm giới hạn, và minItems 3 làm model thêm ý rỗng cho đủ.
# Độ dài summary do fit() giữ, ý quá ngắn thì finish() bỏ.


def show_date(value) -> str:
    """Ngày hệ thống gửi (yyyy-MM-dd hay dd-MM-yyyy) thành dd/MM/yyyy; không đọc được thì để nguyên."""
    s = str(value or "").strip()[:10]
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return f"{m[3]}/{m[2]}/{m[1]}"
    m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", s)
    return f"{int(m[1]):02d}/{int(m[2]):02d}/{m[3]}" if m else s


# tên riêng nằm trong tên cơ quan viết hoa cả chữ: hạ về chữ thường thì phải dựng lại
NAMES = ["Việt Nam", "Chính phủ", "Quốc hội", "Nhà nước", "Hồ Chí Minh", "UBND", "HĐND", "TAND", "VKSND"]
PLACE = re.compile(r"\b(tỉnh|thành phố|quận|huyện|thị xã|phường|xã|thị trấn|đặc khu)\s+(.+)$")
BRANCH = re.compile(r"\b(bộ|sở|cục|vụ|viện|trường|ngân hàng|toà án|tòa án|viện kiểm sát)\s+(\w)")


def org_case(name: str) -> str:
    """Tên cơ quan chép từ đầu văn bản hay viết hoa cả chữ: "BỘ XÂY DỰNG" thành "Bộ Xây dựng", "ỦY BAN NHÂN DÂN TỈNH HƯNG YÊN" thành
    "Ủy ban nhân dân tỉnh Hưng Yên". Tên viết thường sẵn hay chỉ có một từ thì giữ nguyên."""
    name = " ".join(name.split())
    if not name.isupper() or " " not in name:
        return name
    out = name.lower()
    out = BRANCH.sub(lambda m: f"{m[1]} {m[2].upper()}", out)
    out = PLACE.sub(lambda m: f"{m[1]} {m[2].title()}", out)
    for proper in NAMES:
        out = re.sub(rf"\b{proper}\b", proper, out, flags=re.I)
    return out[0].upper() + out[1:]


def opening(doc: dict) -> str:
    """Câu mở dựng từ dữ liệu hệ thống gửi: "<Loại> số <số> ngày <ngày> của <cơ quan> về <trích yếu>."."""
    kind = (doc.get("docType") or "").strip()
    about = re.sub(r"^\s*(V/v|Về việc|Về)\s*:?\s+", "", doc.get("abstract") or "", flags=re.I).strip().rstrip(". ")
    parts = [kind or "Văn bản"]
    if doc.get("symbolNumber"):
        parts.append(f"số {doc['symbolNumber']}")
    if doc.get("documentDate"):
        parts.append(f"ngày {show_date(doc['documentDate'])}")
    if doc.get("issuingOrg"):
        parts.append(f"của {org_case(doc['issuingOrg'])}")
    head = " ".join(parts)
    if not about:
        return head + "."
    if kind == "Thông báo":  # trích yếu của thông báo là cả một cụm danh từ ("Kết luận của ...")
        return f"{head}: {about}."
    return f"{head} về {about[0].lower() + about[1:]}."


def fit(head: str, rest: str, limit: int = SUMMARY_MAX) -> str:
    """Câu mở cộng phần model viết, không quá limit ký tự: bỏ bớt câu cuối của phần model; câu mở quá dài thì cắt trích
    yếu ở dấu phẩy gần nhất, không cắt giữa chữ."""
    if len(head) > 380:
        cut = head.rfind(",", 0, 380)
        head = head[:cut if cut > 150 else head.rfind(" ", 0, 380)].rstrip(" ,") + "."
    out = head
    seen = set(re.findall(r"\w+", head.lower()))
    for s in re.split(r"(?<=[.!?])\s+", rest.strip()):
        w = re.findall(r"\w+", s.lower())
        # model hay nhắc lại câu mở dù lời nhắc đã dặn; câu có từ chín phần mười chữ đã nằm trong câu mở thì bỏ
        if not w or sum(x in seen for x in w) >= 0.9 * len(w):
            continue
        if len(out) + 1 + len(s) <= limit:
            out += " " + s
            seen.update(w)
    return out


def request(doc: dict) -> dict | None:
    """Thân lời gọi llama.cpp cho văn bản doc; None khi không có nội dung để tóm tắt."""
    text = clean(doc.get("text") or "")
    if len(text) < 200:
        return None
    ctx = condense(text)
    ctx = re.sub(r"(^|\n)[^\n,]{2,40}, ngày \d{1,2} tháng \d{1,2} năm \d{4}", r"\1", ctx)  # dòng địa danh, ngày
    head = (f"Loại: {doc.get('docType') or ''}; Số: {doc.get('symbolNumber') or ''}; "
            f"Ngày: {show_date(doc.get('documentDate'))}; Cơ quan: {doc.get('issuingOrg') or ''}; "
            f"Trích yếu: {doc.get('abstract') or ''}")
    return {"messages": [{"role": "user", "content": f"{PROMPT}\n\n{head}\n\nNội dung:\n{ctx}"}],
            "temperature": 0, "max_tokens": 400,
            "response_format": {"type": "json_schema", "json_schema": {"name": "summary", "schema": SCHEMA}},
            "chat_template_kwargs": {"enable_thinking": False}}


def finish(doc: dict, written: dict | None) -> dict:
    """Kết quả theo khuôn Summary của hệ thống. written là JSON model trả; None thì chỉ có câu mở và các việc."""
    written = written or {}
    points = [k.strip() for k in written.get("keyPoints") or [] if isinstance(k, str) and len(k.strip(" ,.;")) >= 15]
    found = actions(clean(doc.get("text") or ""))
    return {
        "summary": fit(opening(doc), str(written.get("summary") or "")),
        "keyPoints": points[:KEYPOINTS_MAX],
        "actions": [{"text": (a["who"] + ": " if a["who"] and a["who"] not in a["text"] else "") + a["text"],
                     "deadline": a["deadline"]} for a in found],
    }
