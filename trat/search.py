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
             "benh vien", "cong an", "quan khu", "bo tu lenh", "kho bac", "hai quan", "tinh uy", "thanh uy", "ban ",
             "quy tin dung", "quy dau tu", "hiep hoi", "lien doan", "tinh doan", "thanh doan", "dang uy", "vien ", "chi cuc")
# cơ quan đứng ngay sau loại văn bản, không có chữ "của", "từ" dẫn trước: chỉ nhận tên chắc chắn, vì "báo cáo kiểm toán nội bộ",
# "biên bản bàn giao" không nói về cơ quan nào
SURE_HEADS = ("ngan hang nha nuoc", "nhnn", "bo ", "so ", "ubnd", "uy ban", "cuc ", "tong cuc", "thanh tra chinh phu", "kiem toan nha nuoc",
              "van phong chinh phu", "chinh phu", "thu tuong", "pho thu tuong", "quoc hoi", "bao hiem xa hoi", "tinh uy", "thanh uy")
# tên bộ, cơ quan hay gõ tắt; trả tên đầy đủ vì hệ thống lọc theo tên cơ quan ghi trong sổ
ORG_SHORT = {"btc": "Bộ Tài chính", "bct": "Bộ Công Thương", "bca": "Bộ Công an", "bqp": "Bộ Quốc phòng", "bnv": "Bộ Nội vụ",
             "btp": "Bộ Tư pháp", "bxd": "Bộ Xây dựng", "byt": "Bộ Y tế", "vpcp": "Văn phòng Chính phủ"}
# loại văn bản gõ tắt, chỉ tính khi đứng ở đầu câu hỏi; "hd" bỏ vì có thể là hợp đồng hay hướng dẫn
TYPE_SHORT = {"cv": "cong van", "qd": "quyet dinh", "tb": "thong bao", "ttr": "to trinh", "tt": "thong tu", "bc": "bao cao",
              "kh": "ke hoach", "nd": "nghi dinh", "nq": "nghi quyet", "ct": "chi thi", "gm": "giay moi", "bb": "bien ban",
              "thu moi": "giay moi"}
# chữ kết thúc tên cơ quan: gặp chữ này thì tên dừng
ORG_STOP = r"(?= ve | ve$| thang| nam (?=\d|nay|ngoai|truoc|roi)| nam$| quy | quy$| tuan| hom | hom$| trong | tu (?=ngay|thang|dau|nam|quy|tuan|hom|\d)| truoc | sau | ngay| co (?!phan)| co$|" \
           r" khong| do | gui| den | den$| nhan duoc| ky | ky$| ma | hoac |,(?! the thao)|\?|$| so | lien quan| nhac|" \
           r" chi dao| huong dan| yeu cau| de nghi| tra loi| \d+ (?:ngay|tuan|thang) )"
# từ đệm ở hai đầu phần từ khoá; so có dấu, vì bỏ dấu thì "dụng", "tử", "gửi" trùng "dung", "từ", "gui"
FILLER = {"tìm", "kiếm", "cho", "tôi", "mình", "giúp", "xem", "các", "những", "nào", "có", "không", "văn", "bản", "về",
          "việc", "liên", "quan", "đến", "tới", "trong", "của", "do", "soạn", "lập", "ký", "nhận",
          "được", "từ", "là", "nhé", "ạ", "với", "hay", "đi", "nội", "dung", "nhắc", "chữ", "cụm", "mới", "hiện", "thị",
          "ra", "ở", "thử", "vb", "mấy", "cái", "hộ", "em", "giùm", "mà", "hồi", "hôm", "ngày", "làm", "vào", "và"}
FILLER_FOLDED = {"tim", "kiem", "cho", "toi", "minh", "giup", "xem", "cac", "nhung", "nao", "co", "khong", "van", "ban",
                 "ve", "viec", "lien", "quan", "den", "trong", "cua", "do", "soan", "lap", "phat", "hanh", "ky", "gui",
                 "nhan", "duoc", "tu", "la", "di", "vb", "may", "cai", "ho", "em", "ma", "hom", "ngay", "lam", "va"}
# từ đệm ở cuối phần từ khoá ít hơn ở đầu: "nhà ở", "trụ sở mới", "họp giao ban" kết thúc bằng chữ có nghĩa
TAIL = {"không", "nhé", "ạ", "ký", "hồi", "hôm", "ngày", "của", "do", "trong", "được", "là", "với", "nào", "có", "đến", "tới", "đi", "soạn",
        "lập", "làm", "và", "mà", "vào", "cho", "các", "những", "này"}
TAIL_FOLDED = {"khong", "nhe", "ky", "hoi", "hom", "ngay", "cua", "do", "trong", "duoc", "la", "nao", "co", "den", "toi", "di", "soan", "lap",
               "lam", "va", "ma", "cac", "nhung", "nay"}
# từ đứng trước loại văn bản ở đầu câu mà không mang nghĩa lọc
LEAD = {"tim", "kiem", "cho", "toi", "minh", "giup", "xem", "cac", "nhung", "may", "cai", "ho", "em", "co", "nao", "loc", "liet", "ke",
        "danh", "sach", "tat", "ca", "va", "hoac"}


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
        self.type_end: int | None = None  # chỗ kết thúc phần loại văn bản, doc_types ghi

    def take(self, start: int, end: int) -> str:
        for i in range(start, end):
            self.used[i] = True
        return self.q[start:end].strip(" ,.?")

    def free(self, start: int, end: int) -> bool:
        return not any(self.used[start:end])

    def rest(self) -> str:
        return "".join(" " if u else c for c, u in zip(self.q, self.used))

    def taken_since(self, before: list[bool]) -> list[tuple[int, int]]:
        """Các đoạn (đầu, cuối) mới được dùng so với lúc before, bỏ khoảng trắng và dấu ở hai mép; hai đoạn chỉ cách nhau khoảng trắng thì gộp."""
        out: list[list[int]] = []
        for i, (old, new) in enumerate(zip(before, self.used)):
            if new and not old and self.q[i] not in " ,.?":
                if out and not self.q[out[-1][1]:i].strip(" ,.?"):
                    out[-1][1] = i + 1
                else:
                    out.append([i, i + 1])
        return [(a, b) for a, b in out]


def _date(day: int, month: int, year: int | None, today: date) -> date | None:
    try:
        return date(year or today.year, month, day)
    except ValueError:
        return None


def _month(month: int, year: int) -> tuple[date, date]:
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _quarter(q: int, year: int) -> tuple[date, date]:
    return date(year, 3 * q - 2, 1), _month(3 * q, year)[1]


def _months_back(today: date, count: int) -> date:
    """Ngày này của count tháng trước, cộng một ngày để khoảng trả về tròn count tháng kể cả hôm nay."""
    index = today.year * 12 + today.month - 1 - count
    year, month = divmod(index, 12)
    return date(year, month + 1, min(today.day, calendar.monthrange(year, month + 1)[1])) + timedelta(days=1)


def _year(word: str | None, today: date) -> int:
    """Năm nói bằng chữ sau tháng, quý: "năm ngoái", "năm trước", "năm 2025"; không nói gì hay "năm nay" là năm nay."""
    if word and word.isdigit():
        return int(word)
    return today.year - 1 if word in ("ngoai", "truoc", "roi") else today.year


def dates(s: Span, today: date) -> tuple[date | None, date | None]:
    """Khoảng ngày văn bản từ câu hỏi; mỗi mẫu tìm thấy được đánh dấu đã dùng."""
    f = s.f
    d = r"(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?"
    now = r"(?:nay|gio|bay gio|hien nay|hien tai|hom nay)"
    y = r"(?:[/-](\d{4})| nam (\d{4}|ngoai|truoc|roi|nay))?"
    rules = [
        (rf"\btu (?:ngay )?{d} (?:den|toi) {now}\b", "since_day"),
        (rf"\btu thang (\d{{1,2}})(?:[/-](\d{{4}}))? (?:den|toi) {now}\b", "since_month"),
        (rf"\btu dau tuan(?: (?:den|toi) {now})?\b", "week_start"),
        (rf"\btu dau thang (?:den|toi) {now}\b", "month_start"), (rf"\btu dau nam (?:den|toi) {now}\b", "year_start"),
        (r"\b(?:giua|tu)(?: ngay)? (\d{1,2}) (?:va|den|toi)(?: ngay)? (\d{1,2})(?: thang |[/-])(\d{1,2})(?:[/-](\d{4}))?\b", "days"),
        (r"\b(\d{1,2}) thang (dau|cuoi) nam(?: (\d{4}|ngoai|truoc|roi|nay))?\b", "part_year"),
        (r"\b(\d{1,2}) thang (?:qua|gan day|gan nhat|vua qua|tro lai day)\b", "last_months"),
        (r"\b(\d{1,2}) tuan (?:qua|gan day|gan nhat|vua qua|tro lai day)\b", "last_weeks"),
        (rf"\btu (?:ngay )?{d} (?:den|toi|-) (?:ngay )?{d}", "range"),
        (r"\btu thang (\d{1,2})(?:[/-](\d{4}))? (?:den|toi|-) thang (\d{1,2})(?:[/-](\d{4}))?", "months"),
        (rf"\btruoc ngay {d}", "before"), (rf"\bsau ngay {d}", "after"),
        (rf"\btu ngay {d}", "from"), (rf"\b(?:den|toi) het ngay {d}", "to"),
        (rf"\b(?:ngay|hom) {d}", "day"),
        (r"\b(?:ngay )?hom nay\b", "today"), (r"\b(?:ngay )?hom qua\b", "yesterday"), (r"\b(?:ngay )?hom kia\b", "two_days_ago"),
        (r"\b(?:hom )?thu (hai|ba|tu|nam|sau|bay)(?= vua qua| tuan nay|$)", "weekday"),
        (r"\btuan nay\b|\btrong tuan\b(?! (?:nay|truoc|qua|roi|sau|toi))", "this_week"), (r"\btuan (?:truoc|qua|roi)\b", "last_week"),
        (r"\btu dau thang\b", "month_start"), (r"\btu dau nam\b", "year_start"), (r"\btu dau quy\b", "quarter_start"),
        (r"\bthang nay\b|\btrong thang\b(?! (?:\d|nay|truoc|qua|roi|sau|toi))", "this_month"), (r"\bthang (?:truoc|roi|vua roi)\b", "last_month"),
        (r"\b(\d{1,3}) ngay (?:qua|gan day|gan nhat|vua qua|tro lai day)\b", "last_days"),
        (r"\bquy nay\b|\btrong quy\b(?! (?:\d|i|nay|truoc|qua|roi))", "this_quarter"), (r"\bquy (?:truoc|roi|vua roi)\b", "last_quarter"),
        (rf"\bquy (\d|i{{1,3}}|iv){y}\b", "quarter"), (rf"\bthang (\d{{1,2}}){y}\b", "month"),
        (r"\bnam nay\b", "this_year"), (r"\bnam (?:ngoai|truoc|roi)\b", "last_year"), (r"\bnam (?:sau|toi)\b", "next_year"),
        (r"\bnam (\d{4})\b", "year"),
        (rf"(?<![\d/]){d}(?![\d/])", "day"),
    ]
    gte = lte = None
    roman = {"i": 1, "ii": 2, "iii": 3, "iv": 4}
    weekdays = {"hai": 0, "ba": 1, "tu": 2, "nam": 3, "sau": 4, "bay": 5}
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
            elif kind == "since_day":
                a, b = _date(int(g[0]), int(g[1]), int(g[2]) if g[2] else None, today), today
                if a is None:
                    continue
            elif kind == "since_month":
                if not 1 <= int(g[0]) <= 12:
                    continue
                a, b = _month(int(g[0]), int(g[1] or today.year))[0], today
            elif kind == "days":
                year = int(g[3]) if g[3] else None
                a, b = _date(int(g[0]), int(g[2]), year, today), _date(int(g[1]), int(g[2]), year, today)
                if a is None or b is None:
                    continue
            elif kind == "part_year":
                count, year = int(g[0]), _year(g[2], today)
                if not 1 <= count <= 12:
                    continue
                a, b = ((date(year, 1, 1), _month(count, year)[1]) if g[1] == "dau"
                        else (date(year, 13 - count, 1), date(year, 12, 31)))
            elif kind == "last_months":
                a, b = _months_back(today, int(g[0])), today
            elif kind == "last_weeks":
                a, b = today - timedelta(days=7 * int(g[0]) - 1), today
            elif kind == "week_start":
                a, b = today - timedelta(days=today.weekday()), today
            elif kind == "weekday":
                a = b = today - timedelta(days=(today.weekday() - weekdays[g[0]]) % 7)
            elif kind == "two_days_ago":
                a = b = today - timedelta(days=2)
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
            elif kind == "last_quarter":
                index = today.year * 4 + (today.month - 1) // 3 - 1
                a, b = _quarter(index % 4 + 1, index // 4)
            elif kind == "quarter":
                qn = int(g[0]) if g[0].isdigit() else roman.get(g[0], 0)
                if not 1 <= qn <= 4:
                    continue
                a, b = _quarter(qn, _year(g[1] or g[2], today))
            elif kind == "month":
                if not 1 <= int(g[0]) <= 12:
                    continue
                a, b = _month(int(g[0]), _year(g[1] or g[2], today))
            elif kind == "this_year":
                a, b = date(today.year, 1, 1), date(today.year, 12, 31)
            elif kind == "last_year":
                a, b = date(today.year - 1, 1, 1), date(today.year - 1, 12, 31)
            elif kind == "next_year":
                a, b = date(today.year + 1, 1, 1), date(today.year + 1, 12, 31)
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


def doc_types(s: Span, values: list[str], limit: int) -> list[str]:
    """Các loại văn bản hỏi tới: loại đứng sớm nhất trong câu, cùng các loại nối ngay sau bằng "và", "hoặc", dấu phẩy ("quyết
    định và thông báo"). Loại đứng sau trong câu là nội dung ("thông tư hướng dẫn ...", "kế hoạch thực hiện chỉ thị 05").
    limit là chỗ bắt đầu phần nội dung. Chữ viết tắt chỉ tính ở đầu câu, vì ở giữa câu nó có thể là chữ khác."""
    hits = []
    for value in values:
        for m in re.finditer(r"\b" + r"[\s\-]+".join(re.escape(w) for w in words(value)) + r"\b", s.f):
            hits.append((m.start(), m.end(), value))
    by_name = {" ".join(words(value)): value for value in values}
    for short, name in TYPE_SHORT.items():
        for m in re.finditer(rf"\b{short}\b", s.f):
            before = re.findall(r"[a-z0-9]+", s.f[:m.start()])
            if name in by_name and all(w in LEAD or w in TYPE_SHORT for w in before):
                hits.append((m.start(), m.end(), by_name[name]))
    found, end = [], None
    for a, b, value in sorted(hits, key=lambda h: (h[0], -h[1])):
        # "phòng kế hoạch", "bộ kế hoạch" là tên nơi; câu đã hỏi "văn bản ..." thì loại đứng sau là nội dung
        place = re.search(r"\b(?:phong|bo|so|vu|cuc|ban) $|\b(?:van ban|vb)\b", s.f[:a])
        if a >= limit or not s.free(a, b) or (place and not found and not re.search(r"\b(?:van ban|vb) $", s.f[:a])):
            continue
        if end is not None and not re.fullmatch(r"\s*(?:,|va|hoac|hay)\s*", s.f[end:a]):
            break
        if end is not None:
            s.take(end, a)
        s.take(a, b)
        found.append(value)
        end = b
    if found:
        s.type_end = end
    return found


def bare_number(s: Span) -> str | None:
    """Số văn bản gõ thiếu ký hiệu: đứng ngay sau loại văn bản ("thông tư 39", "công văn số 8123", "tt 11/2021") hay ở đầu câu
    ("số 8123"). "bão số 13", "kế hoạch thực hiện chỉ thị 05" không phải số của văn bản cần tìm. "công văn 3 ngày qua" cũng không."""
    number = r"(\d{1,5}(?:/\d{4})?)(?![\d/])"
    unit_after = r"(?!\s+(?:ngay|thang|tuan|nam|quy)\b)"
    start = s.type_end or 0
    leads = [r"\s*(?:(?:den|di)\s+)?so\s+" + number]
    if s.type_end is not None:
        leads.append(r"\s+(?:(?:den|di)\s+)?" + number + unit_after)
    for lead in leads:
        m = re.compile(lead).match(s.f, start)
        if m and s.free(m.start(1), m.end(1)):
            text = s.q[m.start(1):m.end(1)]
            so = re.search(r"\bso\s+$", s.f[start:m.start(1)])
            s.take(start + so.start() if so else m.start(1), m.end(1))
            return text
    return None


# chữ mở đầu phần nội dung cần tìm, và riêng các chữ đòi tìm trong toàn văn
FULL_CUE = r"(?:co noi dung|trong noi dung|noi dung|co nhac(?: den| toi)?|nhac (?:den|toi)|co chu|co tu(?= )|co cum tu|" \
           r"trong van ban co|(?<=nao |ban |.vb )noi ve)"
TOPIC_CUE = rf"(?:{FULL_CUE}|ve viec|ve|lien quan (?:den|toi))"


def topic(f: str) -> tuple[int, int]:
    """Đoạn chữ mở đầu phần nội dung cần tìm ("về", "liên quan đến", "có nội dung nhắc tới"...): chỗ bắt đầu và chỗ kết thúc, không
    có thì hết câu. Hỏi tìm trong toàn văn thì lấy chữ dẫn cuối cùng ("tìm trong nội dung công văn đến xem có nhắc vụ ...")."""
    found = [m for m in re.finditer(rf"\b{TOPIC_CUE}\b", f) if f[m.end():].strip(" ?.")]
    if not found:
        return len(f), len(f)
    full = [m for m in found if re.fullmatch(FULL_CUE, m.group())]
    first = full[-1] if full else found[0]
    end = first.end()
    # "có nội dung liên quan tới ...", "nội dung về ...": gộp các chữ dẫn đứng liền nhau
    for m in found:
        if m.start() >= end and not f[end:m.start()].strip():
            end = m.end()
    return first.start(), end


def unit(s: Span, values: list[str]) -> str | None:
    """Đơn vị soạn thảo: "phòng ..." khớp nhiều chữ nhất với một tên trong danh mục; "văn phòng" đứng riêng (không phải
    Văn phòng Chính phủ...) là đơn vị Văn phòng."""
    names = {value: [w for w in words(value) if w != "phong"] for value in values}
    best, span, size = None, None, 0
    for m in re.finditer(r"\bphong ((?:[a-z]+ ?){1,6})", s.f):
        # "văn phòng" không phải "phòng ...", nhưng "công văn phòng pháp chế" thì phải
        if re.search(r"(?<!cong )\bvan $", s.f[:m.start()]):
            continue
        # "trưởng phòng tín dụng", "cán bộ phòng pháp chế": tên phòng nằm trong nội dung, không phải nơi soạn
        if re.search(r"\b(?:truong|giam doc|can bo|nhan vien|chuyen vien|lanh dao) $", s.f[:m.start()]):
            continue
        tail = m.group(1).split()
        for value, want in names.items():
            # viết tắt bằng chữ đầu ("khtc", "cntt"), hay hai chữ đầu khi chỉ một phòng có tên như thế ("phòng hành chính")
            forms = [want, ["".join(w[0] for w in want)]]
            if len(want) > 2 and sum(other[:2] == want[:2] for other in names.values()) == 1:
                forms.append(want[:2])
            for form in forms:
                end = m.start(1) + len(" ".join(form))
                if form and tail[:len(form)] == form and s.free(m.start(), end) and (end - m.start()) > size:
                    best, span, size = value, (m.start(), end), end - m.start()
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


def org_name_at(s: Span, start: int, sure: bool = False) -> tuple[str, int] | None:
    """Tên cơ quan bắt đầu ở start: chữ mở đầu quen thuộc ("bộ", "sở", "ủy ban"...), tên bộ viết tắt, hay tên riêng viết hoa
    ("Vietcombank", "BIDV"). sure chỉ nhận SURE_HEADS. Trả tên và chỗ kết thúc."""
    f = s.f
    short = re.compile(r"[a-z]+\b").match(f, start)
    if short and short.group() in ORG_SHORT and s.free(start, short.end()):
        return ORG_SHORT[short.group()], short.end()
    head = next((h for h in (SURE_HEADS if sure else ORG_HEADS) if f.startswith(h, start)), None)
    if head in ("bo ", "so ", "ban "):
        # câu có dấu thì phân biệt được "bộ" với "bổ nhiệm", "sở" với "số", "ban" với "bản"; câu không dấu thì loại theo chữ sau
        typed = s.q[start:start + len(head)].lower()
        accented = {"bo ": "bộ ", "so ": "sở ", "ban ": "ban "}[head]
        if typed != accented and (s.q != s.f or re.match(r"bo (?:nhiem|sung|tri|phan)|ban (?:giao|hanh)|so \d", f[start:])):
            head = None
    if head:
        end_m = re.search(ORG_STOP, f[start:] + " ")
        end = min(start + (end_m.start() if end_m else len(f) - start), len(f))
        # "bộ giáo dục và đào tạo" là một tên; "bộ tư pháp và bộ nội vụ" là hai, vì sau "và" lại mở đầu một cơ quan
        for link in re.finditer(r"\s+va\s+", f[start:end]):
            after = start + link.end()
            if any(f.startswith(h, after) for h in ORG_HEADS) or f[after:end].split()[0] in ORG_SHORT:
                end = start + link.start()
                break
    else:
        proper = re.compile(r"[A-ZĐ][\w&]+(?:\s+[A-ZĐ][\w&]*)*").match(s.q, start)
        # chữ thường theo ngay sau thì đó là cụm từ viết hoa chữ đầu ("Hội đồng quản trị"), không phải tên riêng
        if not proper or s.q == s.q.upper() or not re.match(ORG_STOP + r"| va | ve |\s*$", f[proper.end():] + " "):
            return None
        end = proper.end()
    if end - start < 3 or not s.free(start, end):
        return None
    return s.q[start:end].strip(" ,.?"), end


def org(s: Span) -> tuple[list[str], str | None]:
    """Các cơ quan hỏi tới và chữ dẫn trước nó: "của", "từ", "đến từ" (văn bản đến) hay "gửi", "trả lời" (văn bản đi). Cơ quan đứng
    ngay sau loại văn bản ("công văn bộ tài chính hướng dẫn ...", "văn bản mà bộ xây dựng gửi về") thì tính như có chữ "của". Hai cơ
    quan nối bằng "và", dấu phẩy thì trả cả hai."""
    cues = [(m.start(), m.end(), m.group(1)) for m in re.finditer(
        r"\b(cua|den tu|tu|gui den|gui toi|gui di cho|gui cho|gui|tra loi|phuc dap|ban hanh boi)\s+", s.f)]
    noun = re.search(r"\b(?:van ban|vb)(?: den| di)?(?: ma)? ", s.f)
    after = s.type_end if s.type_end is not None else noun.end() if noun else None
    if after is not None:
        lead = re.compile(r"\s*(?:den |ma )?").match(s.f, after)
        cues.append((lead.end(), lead.end(), "cua"))
    for cue_start, start, cue in cues:
        if not s.free(cue_start, start):
            continue
        hit = org_name_at(s, start, sure=start == cue_start)
        if not hit:
            continue
        found = []
        while hit:
            name, end = hit
            s.take(start, end)
            found.append(name)
            link = re.compile(r"\s*(?:,|va)\s+").match(s.f, end)
            hit = org_name_at(s, link.end()) if link else None
            if hit:
                s.take(link.start(), link.end())
                start = link.end()
        # cơ quan đứng ngay sau loại văn bản thì không có chữ dẫn để đánh dấu
        s.take(cue_start, cue_start + len(cue) if s.f.startswith(cue, cue_start) else cue_start)
        return found, cue
    return [], None


def urgencies(s: Span, values: list[str]) -> list[str]:
    """Độ khẩn hỏi tới, có thể nhiều hơn một ("khẩn và hỏa tốc"); "thường" trùng quá nhiều chữ khác nên bỏ."""
    found = []
    for value in sorted(values, key=len, reverse=True):
        if fold(value) == "thuong":
            continue
        m = re.search(r"\b" + r"\s+".join(words(value)) + r"\b(?! truong)", s.f)
        if m and s.free(m.start(), m.end()):
            s.take(m.start(), m.end())
            found.append((m.start(), m.end(), value))
    found.sort()
    for (_, end, _), (start, _, _) in zip(found, found[1:]):
        if re.fullmatch(r"\s*(?:,|va|hoac|hay)\s*", s.f[end:start]):
            s.take(end, start)
    return [value for _, _, value in found]


def book(s: Span, types: list[str], cue: str | None, has_unit: bool, found: list[str]) -> str | None:
    """Loại sổ văn bản: đến, đi, nội bộ, hay None khi câu hỏi không nói. Chữ "đến", "đi", "nội bộ" chỉ tính khi đứng ngay sau loại văn
    bản, giữa hai chỗ ấy chỉ có phần đã dùng làm bộ lọc ("văn bản khẩn và hỏa tốc đến")."""
    f = s.f
    nouns = [m.end() for m in re.finditer(r"\b(?:van ban|vb|" + "|".join(re.escape(fold(t)) for t in types) + r")\b", f)]
    if s.type_end is not None:
        nouns.append(s.type_end)

    def after_noun(word: str):
        for m in re.finditer(rf"\b{word}\b", f):
            if not s.free(m.start(), m.end()):
                continue
            for end in nouns:
                between = "".join(" " if used else c for c, used in zip(f[end:m.start()], s.used[end:m.start()]))
                if end <= m.start() and not between.strip(" ,"):
                    return m
        return None

    def spend(pattern: str) -> bool:
        hits = [m for m in re.finditer(pattern, f) if s.free(m.start(), m.end())]
        for m in hits:
            s.take(m.start(), m.end())
        return bool(hits)

    inside, coming, going = after_noun("noi bo"), after_noun("den"), after_noun("di")
    for m in (inside, coming, going):
        if m:
            s.take(m.start(), m.end())
    received = spend(r"\b(?:gui den|gui ve(?! viec)|gui toi|nhan duoc)\b") or cue == "den tu"
    sent = spend(r"\b(?:gui di|phat hanh)\b")
    if cue == "cua":  # "công văn bộ nội vụ gửi tháng 10", "bộ công thương gửi về việc ..."
        spend(r"\bgui\b")
    # "ban hành trong tháng 6", "trình giám đốc" chỉ kể văn bản làm ra thế nào, không phải nội dung
    spend(rf"\bban hanh\b|\btrinh (?:{TITLES}|lanh dao)\b")
    if inside:
        return "internal"
    if coming or received:
        return "incoming"
    if going or sent or cue in ("gui", "gui cho", "gui di cho", "tra loi", "phuc dap") or re.search(r"\b(?:soan|lap)\b", f):
        return "outgoing"
    if cue:
        return "incoming"
    return "outgoing" if has_unit or found[:1] == ["Tờ trình"] else None


def trim(text: str, plain: bool, lead: bool = True) -> str:
    """Bỏ từ đệm ở hai đầu một đoạn chữ. plain là câu gõ không dấu; lead=False thì giữ nguyên đầu đoạn, chỉ bỏ các chữ chỉ số nhiều."""
    filler, tail = (FILLER_FOLDED, TAIL_FOLDED) if plain else (FILLER, TAIL)
    clean = (lambda t: fold(t).strip(",.?")) if plain else (lambda t: t.lower().strip(",.?"))
    tokens = text.split()
    while tokens and [fold(t) for t in tokens[:2]] == ["danh", "sach"]:
        del tokens[:2]
    while tokens and clean(tokens[0]) in (filler if lead else {"việc", "viec", "các", "cac", "những", "nhung"}):
        del tokens[0]
        if lead and [fold(t) for t in tokens[:2]] == ["danh", "sach"]:
            del tokens[:2]
    while tokens and clean(tokens[-1]) in tail:
        tokens.pop()
    if all(clean(t) in filler for t in tokens):
        return ""
    return " ".join(tokens).strip(" ,.?")


def keywords(s: Span) -> str | None:
    """Phần nội dung cần tìm: chữ chưa dùng làm bộ lọc, bỏ từ đệm. Có chữ dẫn ("về", "nhắc đến") thì lấy phần sau nó, kèm phần trước
    nếu phần trước cũng là nội dung ("thực hiện nghị quyết 42 về xử lý nợ xấu")."""
    rest, plain = s.rest(), s.q == s.f
    # "... trong nội dung" ở cuối câu chỉ nhắc lại là tìm trong toàn văn
    rest = rest[:len(rest) - len(re.search(r"(?:\btrong (?:noi dung|van ban))?[ ?.]*$", fold(rest)).group())]
    start, end = topic(fold(rest))
    if start == len(rest):
        return trim(rest, plain) or None
    body = trim(rest[end:], plain, lead=False)
    cue = fold(rest[start:end]).strip()
    before = trim(rest[:start], plain) if cue in ("ve", "ve viec") else ""
    if before and body:
        return " ".join(f"{before} {rest[start:end].strip()} {body}".split())
    return body or before or None


def parse(q: str, today: date, criteria: list[dict], parts: list[dict] | None = None) -> dict:
    """Bộ lọc cho một câu hỏi theo khuôn Search của hệ thống: kind, filters [{key, value}], keywords, fullText.

    parts: danh sách để ghi thêm từng cụm từ trong câu hỏi ứng với bộ lọc nào ({key, start, end}, vị trí tính trên câu đã gộp khoảng trắng),
    cho trang Chạy thử tô lên câu hỏi."""
    allowed = {c.get("key"): c for c in criteria or []}
    s = Span(q)
    filters: list[dict] = []

    def step(key: str, result):
        """Ghi các cụm mà bước vừa rồi đã dùng."""
        nonlocal before
        if parts is not None:
            parts.extend({"key": key, "start": a, "end": b} for a, b in s.taken_since(before))
            before = list(s.used)
        return result
    before = list(s.used)

    def values(key: str) -> list[str]:
        return (allowed.get(key) or {}).get("values") or []

    def add(key: str, value) -> None:
        if value and (key in allowed or key in ("date_gte", "date_lte") and "date" in allowed):
            filters.append({"key": key, "value": str(value)})

    full_text = bool(re.search(rf"\b(?:{FULL_CUE}|toan van)\b", s.f))
    found = step("docType", doc_types(s, values("docType"), topic(s.f)[0]))
    number = step("symbolNumber", symbol(s) or bare_number(s))
    gte, lte = step("date", dates(s, today))
    who = step("signer", signer(s))
    urgent = step("urgency", urgencies(s, values("urgency")))
    orgs, cue = step("org", org(s))
    unit_name = step("unit", unit(s, values("unit")))
    kind = step("kind", book(s, values("docType"), cue, bool(unit_name), found))

    for value in found:
        add("docType", value)
    for value in orgs:
        add("org", value)
    add("unit", unit_name)
    for value in urgent:
        add("urgency", value)
    add("symbolNumber", number)
    add("signer", who)
    add("date_gte", gte.isoformat() if gte else None)
    add("date_lte", lte.isoformat() if lte else None)
    return {"kind": kind, "filters": filters, "keywords": keywords(s), "fullText": full_text}
