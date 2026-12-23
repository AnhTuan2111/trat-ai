"""Tên cơ quan ở góc trên bên trái và chức vụ người ký, đọc bằng luật theo thể thức Nghị định 30/2020/NĐ-CP (issue #13).

Hai thứ này hệ thống quản lý văn bản cần cho trat-extract nhưng model trích thông tin không có nhãn cho chúng (cổng Chính
phủ chỉ ghi cơ quan ban hành dạng rút gọn, không ghi chức vụ), nên đọc từ bố cục chữ. Chữ vào có thể là lớp text của PDF
hay chữ OCR: Trát nối hai cột cùng hàng bằng " | ", hệ thống khác thì nối liền hay xuống dòng.
"""
import re
from difflib import SequenceMatcher

from trat.docmodel import fold

# Quốc hiệu, tiêu ngữ ở cột phải; chữ đã bỏ dấu, viết thường. Chỉ cần đầu quốc hiệu vì OCR hay đọc sai phần sau
# ("CHỦ TGHĨA")
NATIONAL = re.compile(r"cong\s*hoa\s+xa\s+h|doc\s+lap\s*-?\s*tu\s+do")
# Cột trái đã qua phần tên cơ quan: số ký hiệu, tên loại văn bản, trích yếu
STOP = re.compile(r"^\s*(\S+\s+)?so\s*[:\d]|^\s*v\s*/\s*v\b|^\s*(quyet dinh|nghi dinh|nghi quyet|thong tu|cong van|thong bao|"
                  r"chi thi|cong dien|bao cao|to trinh|ke hoach|luat|giay|bien ban|huong dan)\s*$")
NUMBER = re.compile(r"(?<![a-z])so\s*[:\d]")
# Dòng ngày ở cột phải: cột trái cùng hàng vẫn có thể là dòng cuối của tên cơ quan, sau đó thì hết
DATE = re.compile(r"ngay\s+\S*\s*thang")
# Khung chữ ký số của cơ quan sao gửi in đè lên góc trên ("Người ký: CỔNG THÔNG TIN ĐIỆN TỬ CHÍNH PHỦ")
STAMP = re.compile(r"nguoi\s+ky\s*:|e\s*mail\s*:|thoi\s+gian\s+ky|co\s+quan\s*:")
# Tên dài xuống dòng sau dấu phẩy hay một hư từ thì dòng dưới là phần tiếp, kể cả khi nó mở đầu như tên cơ quan
# ("... CHÍNH SÁCH TIỀN LƯƠNG," / "BẢO HIỂM XÃ HỘI ...")
OPEN_END = re.compile(r"(,|\b(va|ve|cua|thuoc|voi|sau|o|gan|tai|cho|tren|trong))\s*$")
# Chữ mở đầu tên một cơ quan; dòng in hoa không mở đầu bằng những chữ này là phần xuống dòng của tên ở dòng trên
HEADS = ("bo ", "cuc ", "so ", "uy ban", "ubnd", "hoi dong", "vu ", "vien ", "trung tam", "ban ", "van phong", "phong ",
         "tong cuc", "ngan hang", "cong ty", "tap doan", "tong cong ty", "chi nhanh", "quoc hoi", "chinh phu", "thu tuong",
         "chu tich", "truong ", "benh vien", "dang ", "dang uy", "tinh uy", "thanh uy", "huyen uy", "cong an", "bo chi huy",
         "toa an", "vien kiem sat", "kiem toan", "lien doan", "doan ", "hoc vien", "dai hoc", "kho bac", "bao hiem",
         "thanh tra", "chi cuc", "mat tran", "hoi ", "quan khu", "bo tu lenh")
# Đơn vị hành chính đứng sau "ỦY BAN NHÂN DÂN", "HỘI ĐỒNG NHÂN DÂN": luôn là phần xuống dòng của cùng một tên
PLACES = ("tinh ", "thanh pho ", "huyen ", "quan ", "thi xa ", "xa ", "phuong ", "thi tran ", "dac khu ")
PREFIX = re.compile(r"^\s*((tm|kt|tl|tuq|q|ttl)\s*\.|(TM|KT|TL|TUQ|TTL)\s)", re.I)
INNER_PREFIX = re.compile(r"\s(TM|KT|TL|TUQ|TTL)\s*\.")


def _letters(text: str) -> list[str]:
    return [c for c in text if c.isalpha()]


def _upper(text: str) -> bool:
    letters = _letters(text)
    return len(letters) >= 2 and sum(c.isupper() for c in letters) >= 0.8 * len(letters)


def _left_column(line: str) -> str:
    """Bỏ quốc hiệu, tiêu ngữ khỏi một dòng phần đầu; còn lại là chữ cột trái (tên cơ quan) hoặc chuỗi rỗng."""
    part = line.split("|")[0]
    folded = fold(part)
    match = NATIONAL.search(folded)
    if match:
        part = part[:match.start()]
    return part.strip(" -_.\t")


def org_names(text: str, max_lines: int = 10) -> tuple[str | None, str | None]:
    """(cơ quan ban hành, cơ quan chủ quản) ở góc trên bên trái; không đọc được thì None."""
    pieces: list[str] = []
    for line in text.splitlines()[:max_lines]:
        folded = fold(line)
        if STAMP.search(folded):
            continue
        part = _left_column(line)
        if STOP.search(fold(part)):
            break
        number = NUMBER.search(fold(part))  # "Số" lẫn giữa dòng khi OCR nối dấu đến, chữ ký số vào cùng hàng
        if number:
            part = part[:number.start()].strip(" -_.\t")
        # tên cơ quan nào cũng từ hai chữ trở lên; bỏ mẩu ký hiệu lẻ như "TT-ĐT", "TTĐT" của dấu đến, bút phê
        if len(part.split()) >= 2 and len(_letters(part)) >= 4 and _upper(part):
            pieces.append(" ".join(part.split()))
        if number or DATE.search(folded):
            break
    groups: list[str] = []
    for part in pieces:
        folded = fold(part) + " "
        after_people = groups and fold(groups[-1]).endswith("nhan dan")
        open_end = groups and OPEN_END.search(fold(groups[-1]))
        if groups and (open_end or (after_people and folded.startswith(PLACES)) or not folded.startswith(HEADS)):
            groups[-1] += " " + part
        else:
            groups.append(part)
    if not groups:
        return None, None
    return groups[-1], (groups[-2] if len(groups) >= 2 else None)


# Chữ có trong mọi chức vụ người ký thường gặp; chữ đã bỏ dấu, viết thường
TITLE = re.compile(r"truong|\bpho\b|chu tich|chu nhiem|thu tuong|giam doc|thong doc|chanh an|chanh van phong|"
                   r"chanh thanh tra|bi thu|uy vien|tong kiem toan|tong thu ky")


def signer_title(text: str, name: str, window: int = 25) -> str | None:
    """Chức vụ thật của người ký: dòng in hoa có chữ chỉ chức vụ gần nhất phía trên dòng có tên, cùng các dòng in hoa
    liền trên nó, dừng ở dòng "KT.", "TM.", "TL.". Khối ký nằm ở cột phải, cùng hàng với danh sách nơi nhận ở cột trái:
    dòng có " | " thì chỉ xét phần sau dấu đó, dòng không có thì bỏ qua các mục nơi nhận ("- Lưu: VT;")."""
    key = fold(" ".join(name.split()))
    if len(key) < 4:
        return None
    lines = text.splitlines()
    at = next((i for i in range(len(lines) - 1, -1, -1) if key in fold(" ".join(lines[i].split()))), None)
    if at is None:
        return None
    title: list[str] = []
    for line in reversed(lines[max(0, at - window):at]):
        part = line.split("|")[-1].strip().lstrip("-").strip()
        # chữ ký hay dấu đọc lẫn vào cuối dòng chức vụ: "BỘ TRƯỞNG Nghịth"
        words = part.split()
        extra = sum(1 for w in words if any(c.islower() for c in w))
        if 0 < extra <= 2 and TITLE.search(fold(" ".join(words[:-extra]))) and _upper(" ".join(words[:-extra])) and not any(c.islower() for w in words[:-extra] for c in w):
            part = " ".join(words[:-extra])
        if PREFIX.match(part):
            # OCR gộp "TM. ỦY BAN THƯỜNG VỤ QUỐC HỘI" với "CHỦ TỊCH", hay "KT. BỘ TRƯỞNG" với "THỨ TRƯỞNG" vào một dòng
            last = max((t for t in TITLES if fold(part).endswith(" " + fold(t))), key=len, default=None)
            if not title and last and (not re.match(r"kt\b", fold(part)) or TITLE.search(fold(part)[:-len(last)])):
                title.insert(0, last)
            break
        inner = INNER_PREFIX.search(part)  # OCR gộp hai dòng "PHÓ THỐNG ĐỐC KT. THỐNG ĐỐC": phần trước "KT." là chức vụ
        stop = inner is not None
        if inner:
            part = part[:inner.start()].strip()
        candidate = (len(_letters(part)) >= 3 and _upper(part) and not re.search(r"[;:()]", part)
                     and (title or TITLE.search(fold(part))))
        if candidate:
            title.insert(0, " ".join(part.split()))
            if len(title) == 3:
                break
        elif title:
            break
        if stop:
            break
    if title:
        return clean_title(" ".join(title))
    # dấu đỏ hay che mất dòng chức vụ, nhưng dòng "KT. THỦ TƯỚNG" phía trên vẫn đọc được: ký thay ai thì người ký là cấp phó của
    # người ấy (Nghị định 30/2020/NĐ-CP, phụ lục I, mục chức vụ của người ký)
    for line in reversed(lines[max(0, at - window):at]):
        m = re.search(r"\bkt\s*[.,]\s*(.+)$", fold(line.split("|")[-1]))
        if m:
            return next((deputy for chief, deputy in DEPUTY if chief in m[1]), None)
    return None


# cấp trưởng và cấp phó ký thay
DEPUTY = (("thu tuong", "PHÓ THỦ TƯỚNG"), ("bo truong, chu nhiem", "PHÓ CHỦ NHIỆM"), ("bo truong", "THỨ TRƯỞNG"), ("chu tich", "PHÓ CHỦ TỊCH"),
          ("thong doc", "PHÓ THỐNG ĐỐC"), ("tong giam doc", "PHÓ TỔNG GIÁM ĐỐC"), ("giam doc", "PHÓ GIÁM ĐỐC"), ("chu nhiem", "PHÓ CHỦ NHIỆM"),
          ("tong kiem toan", "PHÓ TỔNG KIỂM TOÁN"), ("tong thanh tra", "PHÓ TỔNG THANH TRA"), ("tong cuc truong", "PHÓ TỔNG CỤC TRƯỞNG"),
          ("cuc truong", "PHÓ CỤC TRƯỞNG"), ("vu truong", "PHÓ VỤ TRƯỞNG"), ("truong ban", "PHÓ TRƯỞNG BAN"), ("truong phong", "PHÓ TRƯỞNG PHÒNG"),
          ("chanh van phong", "PHÓ CHÁNH VĂN PHÒNG"), ("chanh an", "PHÓ CHÁNH ÁN"), ("vien truong", "PHÓ VIỆN TRƯỞNG"))


# chức vụ người ký hay gặp; dùng để nắn chữ OCR nhiễu ("THÓ THỦ TƯỚNG", "TH TRƯỞNG") về chức vụ gần nhất
TITLES = ("PHÓ THỦ TƯỚNG", "THỦ TƯỚNG", "BỘ TRƯỞNG", "THỨ TRƯỞNG", "PHÓ CHỦ TỊCH", "CHỦ TỊCH", "PHÓ CHỦ NHIỆM",
          "CHỦ NHIỆM", "PHÓ THỐNG ĐỐC", "THỐNG ĐỐC", "PHÓ TỔNG GIÁM ĐỐC", "TỔNG GIÁM ĐỐC", "PHÓ GIÁM ĐỐC", "GIÁM ĐỐC",
          "PHÓ CHÁNH VĂN PHÒNG", "CHÁNH VĂN PHÒNG", "PHÓ VỤ TRƯỞNG", "VỤ TRƯỞNG", "PHÓ CỤC TRƯỞNG", "CỤC TRƯỞNG",
          "PHÓ TRƯỞNG BAN", "TRƯỞNG BAN", "PHÓ TRƯỞNG PHÒNG", "TRƯỞNG PHÒNG", "PHÓ CHÁNH ÁN", "CHÁNH ÁN",
          "PHÓ VIỆN TRƯỞNG", "VIỆN TRƯỞNG", "PHÓ TỔNG KIỂM TOÁN", "TỔNG KIỂM TOÁN", "PHÓ CHÁNH THANH TRA",
          "CHÁNH THANH TRA", "PHÓ TỔNG THANH TRA", "TỔNG THANH TRA", "TỔNG THƯ KÝ", "CHỦ TỊCH NƯỚC", "PHÓ CHỦ TỊCH NƯỚC",
          "TỔNG CỤC TRƯỞNG", "PHÓ TỔNG CỤC TRƯỞNG", "HIỆU TRƯỞNG", "PHÓ HIỆU TRƯỞNG")


SYLLABLE = re.compile(r"^(ngh|ng|nh|ch|gh|gi|kh|ph|qu|th|tr|[bcdghklmnpqrstvx])?[aeiouy]+(ch|ng|nh|[cmnpt])?$")


def _noise(word: str) -> bool:
    """Mẩu OCR không đọc thành một tiếng Việt được, như "NCH", "TH", "HH"."""
    w = re.sub(r"\W", "", fold(word))
    return not w or (len(w) <= 4 and not SYLLABLE.match(w))


def _ratio(a: str, b: str) -> float:
    return SequenceMatcher(None, fold(a), fold(b)).ratio()


def clean_title(title: str) -> str:
    """Nắn chức vụ OCR đọc nhiễu về chức vụ trong TITLES, giữ nguyên chức vụ dài ngoài danh sách.

    Lần lượt: gộp chức vụ bị lặp ("CHỦ TỊCH CHỦ TỊCH"); chữ đã bỏ dấu trùng một chức vụ thì lấy dấu của chức vụ ấy
    ("PHÓ THỦ TƯƠNG"); bỏ mẩu không thành tiếng ở hai đầu khi phần còn lại có một chức vụ ("BỘ TRƯỞNG NCH TH"); giống
    một chức vụ từ 80% trở lên (theo chữ đã bỏ dấu) thì lấy chức vụ ấy ("THÓ THỦ TƯỚNG", "TH TRƯỞNG"). Chức vụ có thêm
    chữ thật ("PHÓ CHỦ TỊCH THƯỜNG TRỰC", "CHÁNH THANH TRA TỈNH") thì giữ nguyên.
    """
    words = title.split()
    half = len(words) // 2
    if len(words) % 2 == 0 and half and words[:half] == words[half:]:
        words = words[:half]
    text = " ".join(words)
    exact = next((t for t in TITLES if fold(t) == fold(text)), None)
    if exact:
        return exact
    best = max(TITLES, key=lambda t: _ratio(t, text))
    inside = [t for t in TITLES if f" {fold(t)} " in f" {fold(text)} "]
    if inside and _ratio(best, text) >= 0.85 and len(fold(best)) > max(len(fold(t)) for t in inside):
        return best  # "RHO THỦ TƯỚNG": chữ đầu là "PHÓ" đọc sai, đừng cắt đi rồi còn lại "THỦ TƯỚNG"
    # chữ của con dấu đứng trước chức vụ: "NAM BỘ TRƯỞNG" (VIỆT NAM), "NHÂN DÂN TỈNH CHỦ TỊCH"
    ending = max((t for t in TITLES if fold(text).endswith(" " + fold(t))), key=len, default=None)
    if ending:
        head = fold(text)[:-len(ending)].strip()
        if len(head.split()) == 1 and head not in ("q", "quyen", "pho", "thu", "tong") and _ratio("PHÓ", head) < 0.6 or "nhan dan" in head:
            return ending
    trimmed = list(words)
    while trimmed and _noise(trimmed[0]):
        trimmed.pop(0)
    while trimmed and _noise(trimmed[-1]):
        trimmed.pop()
    if trimmed != words and any(f" {fold(t)} " in f" {fold(' '.join(trimmed))} " for t in TITLES):
        text = " ".join(trimmed)
        exact = next((t for t in TITLES if fold(t) == fold(text)), None)
        if exact:
            return exact
    best = max(TITLES, key=lambda t: _ratio(t, text))
    if _ratio(best, text) < 0.8:
        return text
    # đã chứa nguyên một chức vụ thì chỉ nắn khi chức vụ gần nhất dài hơn ("HPHÓ THỦ TƯỚNG" thành "PHÓ THỦ TƯỚNG"),
    # để chữ thật đi kèm ("CHÁNH THANH TRA TỈNH", "GIÁM ĐỐC SỞ TƯ PHÁP") không bị cắt
    inside = [t for t in TITLES if f" {fold(t)} " in f" {fold(text)} "]
    if inside and len(fold(best)) <= max(len(fold(t)) for t in inside):
        return text
    return best


def fix_abstract(text: str, value: str) -> str:
    """Thêm chữ đầu trích yếu model bỏ sót: model đánh dấu theo token nên có khi lệch một chữ ở đầu ("định việc lập dự
    toán" thiếu "Quy"). Trích yếu mở bằng chữ thường mà chữ liền trước trên cùng dòng viết hoa chữ đầu thì thêm chữ đó.

    Phần cuối thì không nối: thử lấy nốt dòng và các dòng sau thì trên golden dataset hỏng nhiều văn bản hơn sửa được,
    vì OCR ghép chữ cột bên cạnh và con dấu vào cùng dòng."""
    words = value.split()
    if len(words) < 3 or not value[:1].islower():
        return value
    found = re.search(r"\s+".join(map(re.escape, words[:6])), text)  # chịu được khác nhau về khoảng trắng, xuống dòng
    if not found:
        return value
    start = found.start()
    line_start = text.rfind("\n", 0, start) + 1
    before = text[line_start:start].split()
    if before and before[-1][:1].isupper() and before[-1].isalpha() and not _upper(before[-1]):
        return before[-1] + " " + value
    return value


# Dấu "ĐẾN" cơ quan nhận đóng lên văn bản đến (Số, Ngày, Giờ, Chuyển, Lưu hồ sơ số) và dấu của Cổng Thông tin điện tử
# Chính phủ nằm đè lên phần đầu trang, nên OCR đọc lẫn vào giữa các dòng trích yếu và dòng số, ngày.
_STAMP = [
    re.compile(r"[CG]\w{1,2}NG\s+TH\w{1,2}NG\s+T[IÍ]N\s+[ĐD]I\w[NM]\s+T\w{1,2}\s+CH\w{1,2}NH\s+PH\w", re.I),
    re.compile(r"(?<!\w)[ĐB][ẾE]N\b[\s:.,]*(?:(?:Số|Giờ|Ngày|Chuyển)\s*[:.]?\s*[\w./…,;-]*\s*)+"),
    re.compile(r"(?<!\w)(?:Giờ|Chuyển|Lưu hồ sơ số)\s*:\s*[\w./…,;-]*"),
    re.compile(r"(?<!\w)Ngày\s*:\s*\d{1,2}\s*/[\d./…]*"),
    re.compile(r"(?<!\w)T?TĐT(?:\s*\(\d\))?[.…]*(?!\w)"),
]


_TYPE_TAIL = re.compile(r"\s(QUYẾT ĐỊNH|NGHỊ ĐỊNH|NGHỊ QUYẾT|THÔNG TƯ|CHỈ THỊ|CÔNG ĐIỆN|THÔNG BÁO|KẾ HOẠCH|BÁO CÁO|"
                        r"TỜ TRÌNH|QUY ĐỊNH|QUY CHẾ|HƯỚNG DẪN|LUẬT|PHÁP LỆNH)\s*$")


def strip_stamp(text: str) -> str:
    """Bỏ chữ của dấu "ĐẾN" và dấu Cổng Thông tin điện tử Chính phủ khỏi phần đầu văn bản đã OCR.

    Chỉ bỏ "Số:" khi nó đi sau chữ "ĐẾN", để dòng số ký hiệu ("Số: 421/QĐ-TTg") còn nguyên. Mẩu cột ngăn bởi " | " mà
    bỏ dấu xong không còn gì thì bỏ luôn, dòng trống thì bỏ."""
    out = []
    for line in text.split("\n"):
        parts = []
        for part in line.split(" | "):
            for pat in _STAMP:
                part = pat.sub(" ", part)
            part = " ".join(part.split())
            if part and re.search(r"\w\w", part):
                parts.append(part)
        if parts:
            joined = " | ".join(parts)
            # OCR ghép tên loại văn bản in hoa ở cột phải vào cuối dòng trích yếu ("Quy định chi tiết ... NGHỊ ĐỊNH"):
            # tách tên loại lên dòng riêng đứng trước, như bố cục thật
            m = _TYPE_TAIL.search(joined)
            if m and m.start() > 0 and not _upper(joined[:m.start()]):
                out.extend([m.group(1), joined[:m.start()].rstrip(" |")])
            else:
                out.append(joined)
        elif not line.strip():
            out.append(line)
    return "\n".join(out)


# Phần viết tắt cuối số ký hiệu ("13/VBHN-BQP", "32/2026/NĐ-CP") ứng với cơ quan ban hành; dùng khi không đọc được dòng
# tên cơ quan ở góc trái, như văn bản hợp nhất in quốc hiệu ở đầu trang mà không in tên cơ quan
ISSUER_CODES = {
    "QH": "QUỐC HỘI", "CP": "CHÍNH PHỦ", "TTG": "THỦ TƯỚNG CHÍNH PHỦ", "VPCP": "VĂN PHÒNG CHÍNH PHỦ", "VPQH": "VĂN PHÒNG QUỐC HỘI",
    "UBTVQH": "ỦY BAN THƯỜNG VỤ QUỐC HỘI", "BQP": "BỘ QUỐC PHÒNG", "BCA": "BỘ CÔNG AN", "BTC": "BỘ TÀI CHÍNH",
    "BNG": "BỘ NGOẠI GIAO", "BNV": "BỘ NỘI VỤ", "BTP": "BỘ TƯ PHÁP", "BCT": "BỘ CÔNG THƯƠNG", "BXD": "BỘ XÂY DỰNG",
    "BYT": "BỘ Y TẾ", "BGDĐT": "BỘ GIÁO DỤC VÀ ĐÀO TẠO", "BKHCN": "BỘ KHOA HỌC VÀ CÔNG NGHỆ",
    "BVHTTDL": "BỘ VĂN HÓA, THỂ THAO VÀ DU LỊCH", "BNNMT": "BỘ NÔNG NGHIỆP VÀ MÔI TRƯỜNG",
    "BDTTG": "BỘ DÂN TỘC VÀ TÔN GIÁO", "NHNN": "NGÂN HÀNG NHÀ NƯỚC VIỆT NAM", "TTCP": "THANH TRA CHÍNH PHỦ",
    "BTNMT": "BỘ TÀI NGUYÊN VÀ MÔI TRƯỜNG", "BNNPTNT": "BỘ NÔNG NGHIỆP VÀ PHÁT TRIỂN NÔNG THÔN",
    "BLĐTBXH": "BỘ LAO ĐỘNG - THƯƠNG BINH VÀ XÃ HỘI", "BGTVT": "BỘ GIAO THÔNG VẬN TẢI",
    "BKHĐT": "BỘ KẾ HOẠCH VÀ ĐẦU TƯ", "BTTTT": "BỘ THÔNG TIN VÀ TRUYỀN THÔNG", "KTNN": "KIỂM TOÁN NHÀ NƯỚC",
}


def org_from_symbol(symbol: str | None) -> str | None:
    """Cơ quan ban hành suy từ phần viết tắt cuối số ký hiệu; phần viết tắt không có trong ISSUER_CODES thì None."""
    if not symbol:
        return None
    code = re.split(r"[-/]", symbol.strip().upper())[-1]
    code = re.sub(r"\d+$", "", code)  # "QH15" thành "QH"
    return ISSUER_CODES.get(code)


_KINDS = re.compile(r"^(?:QUYẾT ĐỊNH|NGHỊ ĐỊNH|NGHỊ QUYẾT|THÔNG TƯ(?: LIÊN TỊCH)?|CHỈ THỊ|CÔNG ĐIỆN|THÔNG BÁO|KẾ HOẠCH|BÁO CÁO|TỜ TRÌNH|HƯỚNG DẪN|LUẬT)$")
_DATE_LINE = re.compile(r"\s*(?:(?-i:[A-ZĐ])[\w.]*(?: (?-i:[A-ZĐ])[\w.]*){0,4}\s*,\s*)?ng[àa]y\s*[\d.… ]*\s*th[áaảã]ng\s*[\d.… ]*\s*n[ăa]m\s*[\d.… ]*$", re.I)
_BODY = re.compile(r"^\W*(?:\d{1,3} )?(?:Kính gửi|Căn cứ|Xét |Theo |Thực hiện|Ngày \d|Điều \d|Chương |Trong |Để |Nơi nhận|(?:Thông tư|Nghị định|Quyết định|Nghị quyết|Luật)(?: liên tịch)? số |\d{1,2}[.)] |Tại )")


def abstract_by_rule(text: str) -> str | None:
    """Trích yếu đọc theo vị trí, dùng khi model không tìm ra: công văn thì các dòng từ "V/v" tới "Kính gửi", văn bản có tên loại
    thì các dòng ngay dưới tên loại. OCR ghép địa danh, ngày tháng ở cột phải và dấu đến vào cùng dòng nên phải gỡ ra trước."""
    lines = [" ".join(line.split()) for line in strip_stamp(text).splitlines()[:40]]
    start = next((i for i, line in enumerate(lines[:20]) if re.match(r"\W{0,3}V/v\b", line, re.I)), None)
    letter = start is not None
    if start is None:
        kind = next((i for i, line in enumerate(lines[:20]) if _KINDS.match(line.strip(" .:"))), None)
        if kind is None:
            return None
        start = kind + 1
    out: list[str] = []
    for line in lines[start:start + 9]:
        left, _, right = line.partition(" | ")
        part = re.sub(r"_{3,}.*$", "", _DATE_LINE.sub("", left if letter else f"{left} {right}".strip())).strip(" |")
        part = re.sub(r"\s*\S*\s*\b(?:Ngày|Số|Giờ)\s*:?[\s.\d/]*$", "", part.split("Kính gửi")[0]) if re.search(r"Kính gửi|:[\s.\d/]*$", part) else part
        if not part:
            if "Kính gửi" in line:
                break
            if line or not out:
                continue
            break
        if _BODY.match(part) or re.match(r"(?:Số|ĐẾN)\b", part):
            break
        if _upper(part) and len(_letters(part)) >= 2:
            if out and len(part.split()) > 2:
                break  # tên cơ quan, người ban hành in hoa ở dưới trích yếu
            continue  # mẩu dấu "HỎA TỐC", chữ rác của con dấu
        if out and len(part) <= 5 and not part.rstrip(".,").islower():
            continue  # mẩu dấu đến còn sót ("S150", "Ố")
        out.append(part)
        after = lines[lines.index(line, start) + 1:][:1]
        if "Kính gửi" in line or (part.endswith(".") and not (after and (after[0][:1].islower() or after[0][:1].isdigit()))):
            break
    value = re.sub(r"(?<=\w)- (?=[A-ZĐ])", "-", " ".join(out)).strip(" ;,|")
    return value if len(value.split()) >= 4 else None


_OPENING = re.compile(r"(?:V/v|Về|Kết luận|Ban hành|Quy định|Sửa đổi|Phê duyệt|Hướng dẫn|Triển khai|Thực hiện|Tổ chức|Công bố|Thành lập|Bổ sung|Tăng cường)\b")


def complete_abstract(have: str, read: str | None) -> str:
    """Trích yếu sau khi bù bằng câu đọc theo vị trí (abstract_by_rule). Model để trống hay chỉ đánh dấu được vài chữ thì lấy cả câu
    đọc được, trừ tên luật viết hoa vốn ngắn ("LUẬT CÔNG ĐOÀN"). Model bắt đầu muộn thì thêm phần đầu nếu câu đọc được mở bằng chữ
    hay mở trích yếu, vì ngoài ra phần đầu thường là chữ của dấu đến. Model dừng sớm thì thêm vài chữ cuối nếu câu viết tiếp bằng chữ
    thường; chữ hoa hay số ở đó là câu đầu của thân văn bản."""
    if not read or (_upper(have) and len(have.split()) > 1):
        return have
    if len(have.split()) < 4:
        return read
    at = fold(read).find(fold(have).strip(" ."))
    if at < 0:
        return have
    end = at + len(have.strip(" ."))
    head = read[:at] if at and _OPENING.match(read) else ""
    tail = read[end:]
    if not (re.match(r" [^\W\d_]", tail) and tail[1].islower() and len(tail.split()) <= 12):
        tail = '"' if tail.startswith('"') and have.count('"') % 2 else ""
    return head + have.strip() + tail if head or tail else have


_RANK = re.compile(r"(?:(?:Đại|Thượng|Trung|Thiếu) (?:tướng|tá)|Phó Đô đốc|Chuẩn Đô đốc|Đô đốc) ")


def _person(text: str) -> bool:
    words = _RANK.sub("", text, count=1).split()
    return 2 <= len(words) <= 5 and all(len(w) > 1 and w.isalpha() and w[0].isupper() and w[1:].islower() for w in words)


def whole_name(text: str, name: str) -> str:
    """Họ tên đủ của người ký: model đánh dấu thiếu họ ("Thạnh" trong "Vương Bình Thạnh") hay bỏ cấp bậc quân hàm đứng ngay trước tên
    ("Thượng tướng Võ Minh Lương") thì lấy cả ô chữ chứa tên, nếu ô ấy chỉ gồm một tên người."""
    name = " ".join(name.split())
    for line in reversed(text.splitlines()):
        for cell in line.split("|"):
            cell = re.sub(r"^\W*(?:[^\W\d_]\s+)?", "", " ".join(cell.split()))
            if name in cell and cell != name and _person(cell) and cell.endswith(name):
                return cell
    return name
