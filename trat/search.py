"""Hiểu câu hỏi tra cứu văn bản bằng luật, cho tác vụ trat-search (issue #63).

Hệ thống quản lý văn bản gửi câu hỏi tự nhiên ("công văn đến của Bộ Tài chính tháng trước") cùng ngày hôm nay và danh
sách tiêu chí lọc được (key, type, values gợi ý); Trát trả loại sổ văn bản (đến, đi, nội bộ), các bộ lọc, phần từ khoá
còn lại và có cần tìm trong toàn văn không. Tác vụ này hệ thống chỉ chờ 15 giây, language model chạy CPU không kịp, nên
dùng luật: câu hỏi tra cứu ngắn, các mẫu về ngày, số ký hiệu, độ khẩn, tên cơ quan lặp lại nhiều.

Thứ tự xử lý: tìm các đoạn có nghĩa lọc (ngày, số ký hiệu, loại văn bản, độ khẩn, đơn vị, người ký, cơ quan), đánh dấu
chúng đã dùng, đoán loại sổ văn bản từ chữ quanh đó, rồi phần còn lại bỏ từ đệm thành từ khoá. Mọi so khớp làm trên chữ
đã bỏ dấu, viết thường, cùng độ dài với câu gốc, nên giá trị trả về (tên cơ quan, người ký, từ khoá) cắt từ câu gốc,
giữ nguyên cách người hỏi viết.
server/provider.py gọi parse(); scripts/bench_search.py, scripts/test_search.py dùng để chấm và test.
"""
import calendar
import re
import unicodedata
from datetime import date, timedelta

TITLES = r"(?:ong|ba|anh|chi|dong chi|giam doc|pho giam doc|tong giam doc|pho tong giam doc|chu tich|pho chu tich|" \
         r"truong phong|pho truong phong|thong doc|pho thong doc|bo truong|thu truong|chanh van phong)"
# chữ mở đầu tên cơ quan, so trên chữ đã bỏ dấu
ORG_HEADS = ("ngan hang nha nuoc", "nhnn", "bo ", "so ", "ubnd", "uy ban", "cuc ", "tong cuc", "thanh tra", "kiem toan",
             "van phong chinh phu", "van phong quoc hoi", "van phong trung uong", "van phong chu tich nuoc",
             "chinh phu", "thu tuong", "pho thu tuong", "quoc hoi", "toa an", "vien kiem sat", "bao hiem xa hoi",
             "cong ty", "tong cong ty", "tap doan", "ngan hang", "hoi dong nhan dan", "hdnd", "dai hoc", "truong ",
             "benh vien", "cong an", "quan khu", "bo tu lenh", "kho bac", "hai quan", "tinh uy", "thanh uy", "ban ")
# chữ kết thúc tên cơ quan: gặp chữ này thì tên dừng
ORG_STOP = r"(?= ve | ve$| thang| nam (?=\d|nay|ngoai|truoc|roi)| nam$| quy | quy$| tuan| hom | hom$| trong | tu (?=ngay|thang|dau|nam|quy|tuan|hom|\d)| truoc | sau | ngay| co (?!phan)| co$|" \
           r" khong| do | gui| den | den$| nhan duoc| ky | ky$| ma | hoac |,|\?|$| so | lien quan| nhac)"
# từ đệm ở hai đầu phần từ khoá; so có dấu, vì bỏ dấu thì "dụng", "tử", "gửi" trùng "dung", "từ", "gui"
FILLER = {"tìm", "kiếm", "cho", "tôi", "mình", "giúp", "xem", "các", "những", "nào", "có", "không", "văn", "bản", "về",
          "việc", "liên", "quan", "đến", "tới", "trong", "của", "do", "soạn", "lập", "ký", "nhận",
          "được", "từ", "là", "nhé", "ạ", "với", "hay", "đi", "nội", "dung", "nhắc", "chữ", "cụm", "mới", "hiện", "thị",
          "ra", "ở", "thử", "vb"}
FILLER_FOLDED = {"tim", "kiem", "cho", "toi", "minh", "giup", "xem", "cac", "nhung", "nao", "co", "khong", "van", "ban",
                 "ve", "viec", "lien", "quan", "den", "trong", "cua", "do", "soan", "lap", "phat", "hanh", "ky", "gui",
                 "nhan", "duoc", "tu", "la", "di", "vb"}
DOC_NOUNS = r"(?:van ban|vb|cong van|{types})"


def fold(text: str) -> str:
    """Bỏ dấu, viết thường, đ thành d, giữ nguyên độ dài để vị trí trên chữ đã bỏ dấu trùng vị trí trên câu gốc."""
    out = []
    for ch in text:
        if ch in "đĐ":
            out.append("d")
            continue
        base = unicodedata.normalize("NFD", ch)[0].lower()
        out.append(base if len(base) == 1 else ch.lower())
    return "".join(out)


def words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", fold(text))


class Span:
    """Câu hỏi đang xử lý: chữ gốc, chữ đã bỏ dấu cùng độ dài, và các ký tự đã dùng cho bộ lọc."""

    def __init__(self, q: str):
        self.q = " ".join(q.split())
        self.f = fold(self.q)
        self.used = [False] * len(self.q)

    def take(self, start: int, end: int) -> str:
        for i in range(start, end):
            self.used[i] = True
        return self.q[start:end].strip(" ,.?")

    def free(self, start: int, end: int) -> bool:
        return not any(self.used[start:end])

    def rest(self) -> str:
        return "".join(" " if u else c for c, u in zip(self.q, self.used))


def _date(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        return date(year or today.year, month, day)
    except ValueError:
        return None


def _month(month: int, year: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _quarter(q: int, year: int) -> tuple[date, date]:
    return date(year, 3 * q - 2, 1), _month(3 * q, year)[1]


def dates(s: Span, today: date) -> tuple[date | None, date | None]:
    """Khoảng ngày văn bản từ câu hỏi; mỗi mẫu tìm thấy được đánh dấu đã dùng."""
    f = s.f
    d = r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?"
    rules = [
        (rf"\btu (?:ngay )?{d} (?:den|toi|-) (?:ngay )?{d}", "range"),
        (r"\btu thang (\d{1,2})(?:[/-](\d{4}))? (?:den|toi|-) thang (\d{1,2})(?:[/-](\d{4}))?", "months"),
        (rf"\btruoc ngay {d}", "before"), (rf"\bsau ngay {d}", "after"),
        (rf"\btu ngay {d}", "from"), (rf"\b(?:den|toi) het ngay {d}", "to"),
        (rf"\bngay {d}", "day"),
        (r"\bhom nay\b", "today"), (r"\bhom qua\b", "yesterday"),
        (r"\btuan nay\b", "this_week"), (r"\btuan (?:truoc|qua|roi)\b", "last_week"),
        (r"\btu dau thang\b", "month_start"), (r"\btu dau nam\b", "year_start"), (r"\btu dau quy\b", "quarter_start"),
        (r"\bthang nay\b", "this_month"), (r"\bthang (?:truoc|roi)\b", "last_month"),
        (r"\b(\d{1,3}) ngay (?:qua|gan day|gan nhat|vua qua)\b", "last_days"),
        (r"\bquy nay\b", "this_quarter"), (r"\bquy (\d|i{1,3}|iv)(?:[/-](\d{4})| nam (\d{4}))?\b", "quarter"),
        (r"\bthang (\d{1,2})[/-](\d{4})\b", "month_year"), (r"\bthang (\d{1,2})(?: nam (\d{4}))?\b", "month"),
        (r"\bnam nay\b", "this_year"), (r"\bnam (?:ngoai|truoc|roi)\b", "last_year"), (r"\bnam (\d{4})\b", "year"),
        (rf"(?<![\d/]){d}(?![\d/])", "day"),
    ]
    gte = lte = None
    roman = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
    for pattern, kind in rules:
        for m in re.finditer(pattern, f):
            if not s.free(m.start(), m.end()):
                continue
            g = m.groups()
            a = b = None
            if kind == "range":
                a = _date(int(g[0]), int(g[1]), int(g[2]) if g[2] else None, today)
                b = _date(int(g[3]), int(g[4]), int(g[5]) if g[5] else None, today)
            elif kind == "months":
                a = _month(int(g[0]), int(g[1] or today.year))[0]
                b = _month(int(g[2]), int(g[3] or g[1] or today.year))[1]
            elif kind in ("before", "after", "from", "to", "day"):
                one = _date(int(g[0]), int(g[1]), int(g[2]) if g[2] else None, today)
                if one is None:
                    continue
                a = one + timedelta(days=1) if kind == "after" else one if kind in ("from", "day") else None
                b = one - timedelta(days=1) if kind == "before" else one if kind in ("to", "day") else None
            elif kind == "today":
                a = b = today
            elif kind == "yesterday":
                a = b = today - timedelta(days=1)
            elif kind == "this_week":
                a, b = today - timedelta(days=today.weekday()), today - timedelta(days=today.weekday()) + timedelta(days=6)
            elif kind == "last_week":
                a = today - timedelta(days=today.weekday() + 7)
                b = a + timedelta(days=6)
            elif kind == "month_start":
                a, b = today.replace(day=1), today
            elif kind == "year_start":
                a, b = date(today.year, 1, 1), today
            elif kind == "quarter_start":
                a, b = _quarter((today.month - 1) // 3 + 1, today.year)[0], today
            elif kind == "this_month":
                a, b = _month(today.month, today.year)
            elif kind == "last_month":
                first = today.replace(day=1) - timedelta(days=1)
                a, b = _month(first.month, first.year)
            elif kind == "last_days":
                a, b = today - timedelta(days=int(g[0]) - 1), today
            elif kind == "this_quarter":
                a, b = _quarter((today.month - 1) // 3 + 1, today.year)
            elif kind == "quarter":
                qn = int(g[0]) if g[0].isdigit() else roman.get(g[0], 0)
                if not 1 <= qn <= 4:
                    continue
                a, b = _quarter(qn, int(g[1] or g[2] or today.year))
            elif kind == "month_year":
                if not 1 <= int(g[0]) <= 12:
                    continue
                a, b = _month(int(g[0]), int(g[1]))
            elif kind == "month":
                if not 1 <= int(g[0]) <= 12:
                    continue
                a, b = _month(int(g[0]), int(g[1] or today.year))
            elif kind == "this_year":
                a, b = date(today.year, 1, 1), date(today.year, 12, 31)
            elif kind == "last_year":
                a, b = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
            elif kind == "year":
                if not 1990 <= int(g[0]) <= 2100:
                    continue
                a, b = date(int(g[0]), 1, 1), date(int(g[0]), 12, 31)
            s.take(m.start(), m.end())
            gte = a if a is not None and gte is None else gte
            lte = b if b is not None and lte is None else lte
    return gte, lte


SYMBOL = re.compile(r"(?<![\w/])(\d{1,5}(?:/\d{4})?(?:[/-][A-ZĐa-zđ][\w&.]*)(?:[/-][\w&.]+)*)(?![\w/])")


def symbol(s: Span) -> str | None:
    for m in SYMBOL.finditer(s.q):
        text = m.group(1).rstrip(".")
        if any(c.isalpha() and c.isupper() for c in text) and s.free(m.start(), m.end()):
            # "số", "số ký hiệu" đứng trước cũng là chữ của bộ lọc này
            before = s.f[:m.start()]
            head = re.search(r"(?:so ky hieu|so hieu|ky hieu|so)\s*:?\s*$", before)
            s.take(head.start() if head else m.start(), m.start() + len(text))
            return text
    return None


def catalog_hit(s: Span, values: list[str], limit: int | None = None) -> tuple[str, int, int] | None:
    """Giá trị trong danh mục xuất hiện nguyên trong câu (so chữ đã bỏ dấu, bỏ dấu câu), chọn tên dài nhất; limit giới
    hạn vị trí bắt đầu (loại văn bản chỉ tính ở phần đầu câu, trước chữ "về", "nhắc đến")."""
    best = None
    for value in values:
        pattern = r"\b" + r"[\s\-]+".join(re.escape(w) for w in words(value)) + r"\b"
        for m in re.finditer(pattern, s.f):
            if (limit is None or m.start() < limit) and s.free(m.start(), m.end()):
                if best is None or m.end() - m.start() > best[2] - best[1]:
                    best = (value, m.start(), m.end())
                break
    return best


def topic_start(f: str) -> int:
    """Vị trí chữ mở đầu phần nội dung cần tìm ("về", "nhắc đến", "có nội dung"...); không có thì hết câu."""
    m = re.search(r"\b(?:ve viec|(?<=nao |ban |.vb )noi ve|ve|lien quan den|lien quan toi|nhac den|nhac toi|co noi dung|noi dung|co chu|co cum tu|"
                  r"trong van ban co)\b", f)
    return m.start() if m else len(f)


def unit(s: Span, values: list[str]) -> str | None:
    """Đơn vị soạn thảo: "phòng ..." khớp nhiều chữ nhất với một tên trong danh mục; "văn phòng" đứng riêng (không phải
    Văn phòng Chính phủ...) là đơn vị Văn phòng."""
    best, span = None, None
    for m in re.finditer(r"\bphong ((?:[a-z]+ ?){1,6})", s.f):
        if m.start() >= 4 and s.f[m.start() - 4:m.start()] == "van ":
            continue
        tail = m.group(1).split()
        for value in values:
            want = [w for w in words(value) if w != "phong"]
            end = m.start(1) + len(" ".join(want))
            if want and tail[:len(want)] == want and s.free(m.start(), end) and (
                    best is None or len(want) > len(words(best))):
                best, span = value, (m.start(), end)
    if best:
        s.take(*span)
        return best
    m = re.search(r"\bvan phong\b(?! (?:chinh phu|quoc hoi|trung uong|chu tich|ubnd|uy ban|bo|so|tinh|thanh pho))", s.f)
    if m and "Văn phòng" in values and s.free(m.start(), m.end()):
        s.take(m.start(), m.end())
        return "Văn phòng"
    return None


def signer(s: Span) -> str | None:
    """Người ký: "do <chức danh>? <Họ Tên> ký" hay "<Họ Tên> ký", họ tên là 2-5 chữ viết hoa chữ đầu đứng liền trước
    chữ "ký"; chức danh viết thường ("giám đốc", "phó giám đốc") đứng trước thì bỏ."""
    tokens = [(m.start(), m.end(), m.group()) for m in re.finditer(r"\S+", s.q)]
    for i, (start, end, word) in enumerate(tokens):
        if fold(word) != "ky" or i == 0:
            continue
        j = i
        while j > 0 and i - j < 5 and tokens[j - 1][2][:1].isupper() and tokens[j - 1][2][:1].isalpha():
            j -= 1
        names = [t[2] for t in tokens[j:i]]
        # chức danh viết hoa đầu câu ("Giám đốc Nguyễn Văn An") không phải họ tên
        title = re.match(rf"{TITLES}\s+", fold(" ".join(names)) + " ")
        if title:
            cut = len(fold(" ".join(names))[:title.end()].split())
            names = names[cut:]
        if len(names) < 2 or not s.free(tokens[i - len(names)][0], end):
            continue
        first = i - len(names)
        before = fold(s.q[:tokens[first][0]])
        lead = re.search(rf"(?:\bdo\s+)?(?:{TITLES}\s+)?$", before)
        s.take(lead.start() if lead else tokens[first][0], end)
        return " ".join(names)
    m = re.search(rf"\bdo\s+(?:{TITLES})\s+ky\b", s.f)
    if m and s.free(m.start(), m.end()):
        s.take(m.start(), m.end())
    return None


def org(s: Span) -> tuple[str | None, str | None]:
    """Cơ quan và chữ dẫn trước nó: "của", "từ", "đến từ" (văn bản đến) hay "gửi", "trả lời" (văn bản đi)."""
    f = s.f
    for m in re.finditer(r"\b(cua|den tu|tu|gui den|gui toi|gui cho|gui|tra loi|phuc dap|ban hanh boi)\s+", f):
        start = m.end()
        if not s.free(m.start(), start) or not any(f.startswith(h, start) for h in ORG_HEADS):
            continue
        end_m = re.search(ORG_STOP, f[start:] + " ")
        end = start + (end_m.start() if end_m else len(f) - start)
        end = min(end, len(f))
        if end - start < 3 or not s.free(start, end):
            continue
        value = s.take(start, end)
        s.take(m.start(), start)
        return value, m.group(1)
    return None, None


def parse(q: str, today: date, criteria: list[dict]) -> dict:
    """Bộ lọc cho một câu hỏi theo khuôn Search của hệ thống: kind, filters [{key, value}], keywords, fullText."""
    allowed = {c.get("key"): c for c in criteria or []}
    s = Span(q)
    filters: list[dict] = []

    def add(key: str, value) -> None:
        if value and (key in allowed or key in ("date_gte", "date_lte") and "date" in allowed):
            filters.append({"key": key, "value": str(value)})

    full_text = bool(re.search(r"\b(co noi dung|noi dung co|trong noi dung|nhac den|nhac toi|(?<=nao |ban |.vb )noi ve|co chu|co cum tu|"
                               r"trong van ban co|toan van)\b", s.f))
    sym = symbol(s)
    gte, lte = dates(s, today)
    who = signer(s)
    org_name, org_cue = org(s)
    unit_name = unit(s, (allowed.get("unit") or {}).get("values") or [])
    limit = topic_start(s.f)
    doc = catalog_hit(s, (allowed.get("docType") or {}).get("values") or [], limit)
    if doc:
        s.take(doc[1], doc[2])
    urgency = None
    for value in sorted((allowed.get("urgency") or {}).get("values") or [], key=len, reverse=True):
        m = re.search(r"\b" + r"\s+".join(words(value)) + r"\b(?! truong)", s.f)
        if fold(value) != "thuong" and m and s.free(m.start(), m.end()):
            urgency = value
            s.take(m.start(), m.end())
            break

    f = s.f
    kind = None
    doc_word = DOC_NOUNS.format(types="|".join(re.escape(fold(v)) for v in (allowed.get("docType") or {}).get("values") or []))
    if re.search(rf"\bnoi bo\b", f) and re.search(rf"\b{doc_word}\s+noi bo\b", f):
        kind = "internal"
        m = re.search(r"\bnoi bo\b", f)
        s.take(m.start(), m.end())
    elif re.search(r"\b(den|nhan duoc|gui den|gui ve|nhan)\b", f) and (
            re.search(rf"\b{doc_word}(?:\s+(?:khan|thuong khan|hoa toc|mat))?\s+den\b", f)
            or re.search(r"\b(nhan duoc|gui den|gui ve|den tu)\b", f)):
        kind = "incoming"
    elif re.search(rf"\b{doc_word}\s+di\b|\b(gui di|phat hanh|soan|lap)\b", f) or org_cue in ("gui", "gui cho", "tra loi",
                                                                                                  "phuc dap"):
        kind = "outgoing"
    elif org_cue in ("cua", "tu", "den tu", "ban hanh boi"):
        kind = "incoming"
    elif unit_name or (doc and doc[0] == "Tờ trình"):
        kind = "outgoing"
    # chữ "đến", "đi", "gửi đến", "nhận được" chỉ loại sổ văn bản thì không phải từ khoá
    for m in re.finditer(rf"\b{doc_word}\s+(den|di)\b", f):
        s.take(m.start(1), m.end(1))
    for m in re.finditer(r"\b(gui den|gui ve|nhan duoc|gui di|phat hanh)\b", f):
        if s.free(m.start(), m.end()):
            s.take(m.start(), m.end())

    add("docType", doc[0] if doc else None)
    add("org", org_name)
    add("unit", unit_name)
    add("urgency", urgency)
    add("symbolNumber", sym)
    add("signer", who)
    add("date_gte", gte.isoformat() if gte else None)
    add("date_lte", lte.isoformat() if lte else None)

    rest = s.rest()
    start = topic_start(fold(rest))
    tail = rest[start:] if start < len(rest) else rest
    # bỏ chữ mở đầu phần nội dung rồi bỏ từ đệm ở hai đầu, giữ nguyên các chữ ở giữa
    tail = re.sub(r"^\s*(?:về việc|nói về|về|liên quan (?:đến|tới)|nhắc (?:đến|tới)|có nội dung|nội dung|có chữ|có cụm từ|"
                  r"trong văn bản có)\s*", "", tail.strip(), flags=re.I)
    tokens = tail.split()
    plain = s.q == s.f  # câu gõ không dấu thì so từ đệm trên chữ không dấu
    filler = FILLER_FOLDED if plain else FILLER
    clean = (lambda t: fold(t).strip(",.?")) if plain else (lambda t: t.lower().strip(",.?"))
    while tokens and (clean(tokens[0]) in filler or [fold(t) for t in tokens[:2]] == ["danh", "sach"]):
        # "danh sách" chỉ là từ đệm khi đứng đầu ("cho tôi danh sách ..."); ở cuối thì là chữ thật ("ngân sách")
        del tokens[:2 if [fold(t) for t in tokens[:2]] == ["danh", "sach"] else 1]
    while tokens and clean(tokens[-1]) in filler:
        tokens.pop()
    keywords = " ".join(tokens).strip(" ,.?") or None
    if keywords and all(clean(t) in filler for t in keywords.split()):
        keywords = None
    return {"kind": kind, "filters": filters, "keywords": keywords, "fullText": full_text}
