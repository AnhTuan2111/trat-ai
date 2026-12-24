"""Đọc trang hộ chiếu từ chữ OCR bằng luật, cho trat-form (issue #58).

Hệ thống gọi trat-form gửi mọi tệp đính kèm của hồ sơ với cùng một khuôn, gồm cả bản chụp hộ chiếu. Trang hộ chiếu nào cũng có những
trường như nhau, nên không cần language model: hai dòng mã máy (ICAO 9303) có số kiểm tra để biết đọc đúng hay chưa, còn họ tên, ngày cấp,
quốc tịch lấy từ chữ nằm dưới hay sau nhãn "Surname", "Date of issue". Không đủ số hộ chiếu, họ tên và một ngày thì trả None để nơi gọi
đi đường khác.
"""
import re
from difflib import SequenceMatcher

from trat.formmodel import country_code, dates, fold

LABELS = {
    "surname": r"surname|family name|\bnom\b|\bapellidos?\b",
    "given": r"given ?names?|pr[ée]noms?|vornamen|first name|\bnombres?\b",
    "full": r"full name|ho va ten",
    "nation": r"nationality|nationalit|quoc tich",
    "dob": r"date of birth|naissance|geburtstag|ngay sinh",
    "sex": r"\bsexe?\b|gioi tinh",
    "number": r"passport ?(?:no|number)|du passeport|passeport n|so ho chieu",
    "issue": r"date of issue|d[eé]livrance|ngay cap",
    "expiry": r"date of expir|expiration|valid until|co gia tri den",
}
WORDS = re.compile(r"surname|family|\bname\b|names?\b|\bnom\b|prenoms?|vornamen|nationalit\w*|staatsangehorigkeit|date\b|\bof\b|birth|\bde\b|naissance|geburtstag|\bsexe?\b|"
                   r"passport|passeport|reisepass|\bno\b|\bn[°ºo]\b|number|\bdu\b|issue|delivrance|\w*expir\w*|d'|valid until|given|first|full|type|code|country|issuing|state|[/.:()\-°º]|ho va ten|"
                   r"quoc tich|ngay sinh|gioi tinh|so ho chieu|ngay cap|co gia tri den|\bho chieu\b")
MONTH = {m: i for i, names in enumerate(("jan", "feb fev", "mar", "apr avr", "may mai", "jun juin", "jul juil", "aug aou", "sep", "oct okt", "nov", "dec dez"), 1) for m in names.split()}
CODE2 = {"JPN": "JP", "KOR": "KR", "PRK": "KP", "CHN": "CN", "TWN": "TW", "HKG": "HK", "FRA": "FR", "D": "DE", "DEU": "DE", "GBR": "GB", "USA": "US", "AUS": "AU", "NZL": "NZ",
         "RUS": "RU", "SGP": "SG", "THA": "TH", "LAO": "LA", "KHM": "KH", "IND": "IN", "ITA": "IT", "ESP": "ES", "NLD": "NL", "SWE": "SE", "POL": "PL", "BRA": "BR",
         "CAN": "CA", "CUB": "CU", "IDN": "ID", "MYS": "MY", "PHL": "PH", "CHE": "CH", "BEL": "BE", "VNM": "VN", "AUT": "AT", "DNK": "DK", "NOR": "NO", "FIN": "FI",
         "PRT": "PT", "GRC": "GR", "CZE": "CZ", "HUN": "HU", "UKR": "UA", "TUR": "TR", "ISR": "IL", "ARE": "AE", "QAT": "QA", "EGY": "EG", "ZAF": "ZA", "MEX": "MX",
         "ARG": "AR", "CHL": "CL", "PAK": "PK", "BGD": "BD", "LKA": "LK", "MMR": "MM", "MNG": "MN", "IRL": "IE", "BRN": "BN", "TLS": "TL", "NPL": "NP"}
SURNAME_FIRST = {"JP", "KR", "KP", "CN", "TW", "HK", "VN", "KH", "SG"}
ALSO_NAMES = {"jordan", "georgia", "georgian", "german", "france", "israel", "chile"}  # tên nước cũng là tên người
TO_DIGIT = str.maketrans("OQDILZSBG", "000112586")


def check(text: str) -> str:
    """Số kiểm tra ICAO 9303: chữ số giữ nguyên, A là 10 tới Z là 35, "<" là 0, nhân lần lượt 7, 3, 1, cộng lại lấy dư cho 10."""
    return str(sum((0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55) * (7, 3, 1)[i % 3] for i, c in enumerate(text)) % 10)


def _short_date(six: str, birth: bool, year_now: int) -> str | None:
    y, m, d = int(six[:2]), int(six[2:4]), int(six[4:])
    if not (1 <= m <= 12 and 1 <= d <= 31):
        return None
    year = 2000 + y if not birth or 2000 + y <= year_now - 10 else 1900 + y
    return f"{year}-{m:02d}-{d:02d}"


def mrz(text: str, year_now: int = 2026) -> dict:
    """Những gì chắc chắn trong hai dòng mã máy: mỗi trường có số kiểm tra chỉ lấy khi số ấy khớp."""
    out: dict = {}
    for line in text.splitlines():
        s = re.sub(r"[\s|]", "", line).upper().replace("«", "<<").replace("‹", "<")
        if len(s) < 28 or "<" not in s and not re.match(r"[A-Z0-9]{9}\d", s):
            continue
        m = re.match(r"P[A-Z<]([A-Z<]{3})([A-Z<]{5,})$", s)
        if m and "<<" in m[2].strip("<"):
            surname, _, given = m[2].partition("<<")
            out |= {"surname": " ".join(surname.replace("<", " ").split()), "given": " ".join(given.split("<<")[0].replace("<", " ").split()), "issuer": m[1].strip("<")}
            continue
        number, digit, nation, birth, sex, expiry = s[:9], s[9:10], s[10:13], s[13:20].translate(TO_DIGIT), s[20:21], s[21:28].translate(TO_DIGIT)
        if not (birth.isdigit() and expiry.isdigit() and len(expiry) == 7 and re.fullmatch(r"[A-Z<0-9]{3}", nation) and re.fullmatch(r"[A-Z0-9<]{9}", number)):
            continue
        born, ends = check(birth[:6]) == birth[6], check(expiry[:6]) == expiry[6]
        if born:
            out["dob"] = _short_date(birth[:6], True, year_now)
        if ends:
            out["expiry"] = _short_date(expiry[:6], False, year_now)
        if check(number) == digit.translate(TO_DIGIT):
            out["number"] = number.rstrip("<")
        if (born or ends) and sex in "MF":
            out["sex"] = sex
        if born or ends:
            out["nation3"] = nation.strip("<")
    return out


def _date(text: str) -> str | None:
    t = fold(text)
    m = re.search(r"\b(\d{1,2})[\s./-]*([a-z]{3,9})[\s./-]*(?:[il][\s./-]+)?(?:[a-z]{3,9}[\s./-]*)?(\d{4}|\d{2})\b", t)
    if m and m[2][:3] in MONTH:
        year = int(m[3])
        if year < 100:  # hộ chiếu Pháp, Đức ghi năm hai chữ số: "06 AUG / AOÛT 22"; hộ chiếu có hạn mười năm nên năm xa nhất cũng chỉ hơn chục năm tới
            year += 2000 if year <= 41 else 1900
        return f"{year}-{MONTH[m[2][:3]]:02d}-{int(m[1]):02d}"
    m = re.search(r"\b(\d{4})[\s./-](\d{2})[\s./-](\d{2})\b", t)
    if m:
        return f"{m[1]}-{m[2]}-{m[3]}" if 1 <= int(m[2]) <= 12 else None
    m = re.search(r"\b(\d{2})[\s./-](\d{2})[\s./-](\d{4})\b", t)
    if m and 1 <= int(m[2]) <= 12:
        return f"{m[3]}-{m[2]}-{m[1]}"
    return (dates(text) or [None])[0]


def _is_code(line: str) -> bool:
    """Dòng mã máy, kể cả khi OCR đọc hỏng các dấu "<": dài, toàn chữ hoa và số, gần như không có dấu cách."""
    s = line.strip()
    return len(re.sub(r"[\s|]", "", s)) >= 28 and s.count(" ") <= 2 and not any(c.islower() for c in s)


def _nation(value: str) -> str | None:
    v = value.strip(" .,:/")
    return CODE2.get(v.upper()) or country_code(v)


def _pieces(text: str) -> list[tuple[str | None, str]]:
    """Chữ trên trang tách thành từng mẩu theo thứ tự đọc: (khoá, nhãn) hay (None, giá trị). OCR hay ghép nhãn của hàng này với giá trị
    của hàng trên vào một dòng ("Nationality/Nationalité AMY") nên phải tách ngay trong ô, không dựa vào dòng."""
    out: list[tuple[str | None, str]] = []
    for line in text.splitlines():
        if _is_code(line):
            continue  # đọc riêng ở mrz()
        for cell in line.split("|"):
            name, at = fold(cell), 0
            for run in re.finditer(rf"(?:(?:{WORDS.pattern})\s*)+", name):
                label = next((k for k, pattern in LABELS.items() if re.search(pattern, run[0])), None)
                if not label and not set(re.findall(r"[a-z]+", run[0])) - {"de", "du", "of", "no", "d"}:
                    continue  # dấu chấm, gạch chéo nằm giữa giá trị, hay tiếng đệm của họ như "DE VRIES"
                out.append((None, cell[at:run.start()]))
                out.append((label or "other", run[0]))
                at = run.end()
            out.append((None, cell[at:]))
    return [(k, v.strip(" .,:;/")) for k, v in out if v.strip(" .,:;/")]


def printed(text: str) -> dict[str, str]:
    """Giá trị in trên trang. Tên, quốc tịch lấy ở mẩu hợp kiểu gần nhất sau nhãn; ba ngày thì ngày sớm nhất là ngày sinh, muộn nhất là
    ngày hết hạn; số hộ chiếu là mẩu đầu tiên có dạng số hộ chiếu."""
    pieces, found, used = _pieces(text), {}, set()
    is_name = lambda v: (re.fullmatch(r"[^\W\d_]+(?:[ '.-]+[^\W\d_]+)*", v) and len(v) > 1 and v.upper() == v and (not _nation(v) or fold(v) in ALSO_NAMES)
                         and fold(v) not in ("specimen", "m/m", "f/f", "mm", "ff"))
    def capitals(v: str) -> str:
        """Phần chữ hoa ở đầu mẩu: "O AISYAH Staatsangeh@rigkeit" có chữ O là vết ảnh thẻ, còn nhãn đọc hỏng ở sau thì viết thường."""
        words = v.split()
        while words and (len(words) > 1 and words[0] in ("O", "0", "Q")):
            words.pop(0)
        return " ".join(words[:next((n for n, w in enumerate(words) if w.upper() != w), len(words))])

    pieces = [(k, capitals(v) or v) if k is None and not _nation(v) else (k, v) for k, v in pieces]
    for key in ("surname", "given", "full", "nation"):
        for i, (label, _) in enumerate(pieces):
            if label != key:
                continue
            for k in range(i + 1, min(i + 9, len(pieces))):
                if pieces[k][0] is None and k not in used and (_nation(pieces[k][1]) if key == "nation" else is_name(pieces[k][1])):
                    found[key] = pieces[k][1]
                    used.add(k)
                    break
            break
    values = [v for k, v in pieces if k is None]
    days = sorted({d for v in values for d in [_date(v)] if d and "1900" < d < "2100"})
    if len(days) >= 2:
        found["dob"], found["expiry"] = days[0], days[-1]
        if len(days) >= 3:
            found["issue"] = days[1]
    elif days and "dob" in {k for k, _ in pieces}:
        found["dob"] = days[0]
    number = next((m[0].replace(" ", "") for v in values if not _date(v) for m in [re.search(r"(?<![A-Z0-9])[A-Z]{0,2} ?\d{6,9}(?!\d)", v)] if m), None)
    if number:
        found["number"] = number
    sex = next((v for v in values if re.fullmatch(r"[MF](?: ?/ ?[MF])?|nam|n[ữu]|male|female", v, re.I)), None)
    if sex:
        found["sex"] = sex
    return found


def _best(shown: str | None, coded: str | None) -> str | None:
    """Tên in trên trang giữ được dấu nên lấy trước; nhưng OCR làm rơi mất chữ lạ ("WINIEWSKI" thay vì "WIŚNIEWSKI") thì tên trong mã máy, viết
    không dấu, đáng tin hơn."""
    if shown and coded and len(coded) > len(shown) and SequenceMatcher(None, fold(shown), fold(coded)).ratio() >= 0.75:
        return coded
    return shown or coded


def read(text: str) -> dict | None:
    """Một phần tử members của khuôn tờ khai; None khi chữ không phải trang hộ chiếu hay đọc không đủ."""
    name = fold(text)
    # thị thực cũng có đủ nhãn họ tên, số hộ chiếu, và mã máy mở bằng V, nhưng số và ngày trong đó là của thị thực
    visa = re.search(r"\bvisa\b|thi thuc", name) and not re.search(r"(?m)^\s*P[<A-Z][A-Z]{3}[A-Z<]*<<", text)
    code = {} if visa else mrz(text)
    if not (code.get("number") or re.search(r"passport|passeport|reisepass|pasaporte|ho chieu", name)
            and sum(bool(re.search(p, name)) for p in LABELS.values()) >= 4):
        return None
    seen = printed(text)
    number, shown = code.get("number"), seen.get("number")
    if shown and (not number or number.rstrip("0") == shown.rstrip("0")):
        number = shown  # OCR đọc "<" ở cuối thành "0" thì số kiểm tra vẫn khớp, vì cả hai cùng tính là 0
    surname, given = (_best(seen.get(k), code.get(k)) for k in ("surname", "given"))
    nation = CODE2.get(code.get("nation3", "")) or _nation(seen.get("nation", "")) or CODE2.get(code.get("issuer", ""))
    parts = [surname, given] if nation in SURNAME_FIRST else [given, surname]
    full = seen.get("full") or " ".join(p for p in parts if p) or None
    birth, issue, expiry = code.get("dob") or seen.get("dob"), seen.get("issue"), code.get("expiry") or seen.get("expiry")
    if not (number and full and (birth or expiry)):
        return None
    if visa:
        issue = expiry = None
    sex = code.get("sex") or {"m": "M", "f": "F", "n": "M" if fold(seen.get("sex", "")).startswith("nam") else "F"}.get(fold(seen.get("sex", " "))[:1])
    return {"fullName": " ".join(full.split()), "dateOfBirth": birth, "gender": {"M": "Nam", "F": "Nữ"}.get(sex), "currentNationality": seen.get("nation"),
            "currentNationalityCode": nation, "passportNumber": number, "passportIssueDate": issue, "passportExpiryDate": expiry,
            "confidence": 0.95 if code.get("number") and code.get("dob") else 0.7}


# chữ có trên tờ khai, công văn, danh sách mà không có trên trang hộ chiếu; tờ khai song ngữ cũng có đủ nhãn "Date of birth", "Nationality"
PRESS_FORM = re.compile(r"de nghi|to khai|kinh gui|phong vien|bao chi|press agency|media delegation|application|danh sach|curriculum|journalist|reporter|correspondent")


# giấy tờ có thông tin về một người cụ thể; vé máy bay, danh mục thiết bị thì không có chữ nào trong này
ABOUT_PERSON = re.compile(r"ho chieu|passport|passeport|ngay sinh|sinh ngay|nam sinh|date of birth|birth ?date|\bborn\b|quoc tich|nationality|citizen|visa|thi thuc")


def members(text: str) -> list[dict]:
    """Mỗi hộ chiếu trong tệp là một người. Tệp chụp nhiều hộ chiếu thì tách sau mỗi cặp dòng mã máy. Không phải hộ chiếu thì trả []."""
    if PRESS_FORM.search(fold(text)):
        return []
    parts, current, codes = [], [], 0
    for line in text.splitlines():
        current.append(line)
        if _is_code(line):
            codes += 1
            if codes == 2:
                parts.append("\n".join(current))
                current, codes = [], 0
        elif codes and line.strip():
            codes = 0
    if any(line.strip() for line in current):
        parts.append("\n".join(current))
    people = {p["passportNumber"]: p for p in map(read, parts) if p}
    if not people:
        whole = read(text)
        return [whole] if whole else []
    return list(people.values())
