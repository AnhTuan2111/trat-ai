"""Đọc tờ khai hoạt động báo chí của hãng nước ngoài (mẫu 01/BC-BNG) cho trat-form bằng model nhỏ thay cho Gemma.

Gemma viết ra từng token của cả tờ JSON nên trên CPU của cụm một tờ một người mất hơn một phút, tờ 12 người mất hơn tám phút.
Ở đây model không viết gì: multilingual-e5-small gắn cho từng token trong chữ OCR một nhãn trường (họ tên, ngày sinh, số hộ
chiếu...), nên cả tờ chỉ cần một hai lượt qua model. Giá trị trả về là chữ cắt ra từ tờ khai, model không bịa được chữ nào.

Các bước:
1. `FormModel.tag` cắt chữ thành cửa sổ 512 token gối nhau, cộng điểm ở phần gối, chọn nhãn cho từng token rồi ghép thành
   đoạn chữ. Một lối ra riêng của model đánh dấu chỗ bắt đầu thông tin của từng người, để biết trường nào của ai, kể cả
   khi danh sách kẻ bảng và một ô bị cắt thành nhiều dòng.
2. `fill` xếp các đoạn vào khuôn JSON client gửi: đổi ngày sang yyyy-MM-dd, tách ngày đầu, ngày cuối, đổi tên nước thành mã
   hai chữ, nhặt tỉnh từ địa điểm, sửa email mất ký tự "@".

Khuôn có khoá mà `KNOWN` không có thì `supports` trả False và server/provider.py dùng Gemma như trước. Model train bằng
scripts/train_form.py trên tờ khai tự sinh (scripts/form_synth.py), vì tờ khai thật có thông tin hộ chiếu.
"""
import json
import os
import re
import threading
import unicodedata
from pathlib import Path

WINDOW, OVERLAP = 512, 128
FAR = 40  # số ký tự tối đa giữa hai mẩu của cùng một trường nằm ngoài bảng
TOP_KEYS = {"documentTitle": "TITLE", "documentNumber": "NUMBER", "pressAgency": "AGENCY", "address": "ADDRESS", "phone": "PHONE",
            "fax": "FAX", "email": "EMAIL", "country": "COUNTRY", "placeVisa": "VISA", "activityPurpose": "PURPOSE",
            "activityContent": "CONTENT", "location": "LOCATION", "hostAgency": "HOST", "signer": "SIGNER", "signDate": "SIGNDATE"}
MEMBER_KEYS = {"fullName": "NAME", "dateOfBirth": "DOB", "gender": "GENDER", "currentNationality": "NAT", "originalNationality": "NAT0",
               "passportNumber": "PASS", "passportIssueDate": "ISSUE", "passportExpiryDate": "EXPIRY", "position": "POS",
               "placeVisa": "MVISA", "address": "MADDR", "phone": "MPHONE", "fax": "MFAX", "email": "MEMAIL"}
DERIVED = {"representative", "position", "passportNumber", "provinces", "startDate", "endDate", "members"}
MEMBER_DERIVED = {"currentNationalityCode", "originalNationalityCode", "confidence"}
DATES = {"DOB", "ISSUE", "EXPIRY", "SIGNDATE"}
MONTHS = {m: i for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
LUNAR = {"gieng": 1, "hai": 2, "ba": 3, "tu": 4, "nam": 5, "sau": 6, "bay": 7, "tam": 8, "chin": 9, "muoi": 10, "muoi mot": 11, "chap": 12,
         "muoi hai": 12}


def fold(text: str) -> str:
    text = unicodedata.normalize("NFD", (text or "").lower().replace("đ", "d"))
    return "".join(c for c in text if not unicodedata.combining(c))


_COUNTRY_ROWS = """JP|nhat ban,nhat,japan,japanese
KR|han quoc,south korea,korea,korean,republic of korea,dai han dan quoc
KP|trieu tien,north korea
CN|trung quoc,china,chinese,p.r. china,people's republic of china
TW|dai loan,taiwan,taiwanese
HK|hong kong,hongkong
FR|phap,france,french
DE|duc,germany,german
GB|anh,vuong quoc anh,united kingdom,uk,british,great britain,england,lien hiep anh
US|my,hoa ky,united states,usa,u.s.a.,american,united states of america,us
AU|uc,australia,australian,o-xtray-li-a
NZ|niu di-lan,new zealand,new zealander
RU|nga,lien bang nga,russia,russian,russian federation
SG|xinh-ga-po,singapore,singaporean,xin-ga-po
TH|thai lan,thailand,thai
LA|lao,laos,lao pdr,laotian
KH|cam-pu-chia,campuchia,cambodia,cambodian
IN|an do,india,indian
IT|y,italia,italy,italian
ES|tay ban nha,spain,spanish
PT|bo dao nha,portugal,portuguese
NL|ha lan,netherlands,dutch,the netherlands
SE|thuy dien,sweden,swedish
NO|na uy,norway,norwegian
DK|dan mach,denmark,danish
FI|phan lan,finland,finnish
PL|ba lan,poland,polish
CZ|sec,cong hoa sec,czech,czech republic,czechia
HU|hung-ga-ri,hungary,hungarian
UA|u-crai-na,ukraine,ukrainian
AT|ao,austria,austrian
BR|bra-xin,brazil,brazilian
AR|ac-hen-ti-na,argentina,argentine
MX|me-hi-co,mexico,mexican
CA|ca-na-da,canada,canadian
CU|cu ba,cuba,cuban
ID|in-do-ne-xi-a,indonesia,indonesian
MY|ma-lai-xi-a,malaysia,malaysian
PH|phi-lip-pin,philippines,filipino,philippine
MM|mi-an-ma,myanmar,burmese
CH|thuy si,switzerland,swiss
BE|bi,belgium,belgian
IE|ai-len,ireland,irish
TR|tho nhi ky,turkey,turkish,turkiye
IL|i-xra-en,israel,israeli
IR|i-ran,iran,iranian
AE|cac tieu vuong quoc a rap thong nhat,united arab emirates,uae
QA|ca-ta,qatar,qatari
SA|a rap xe-ut,saudi arabia,saudi
EG|ai cap,egypt,egyptian
ZA|nam phi,south africa,south african
GH|ga-na,ghana,ghanaian
NG|ni-giê-ri-a,nigeria,nigerian
KE|ke-ni-a,kenya,kenyan
KZ|ca-dac-xtan,kazakhstan,kazakh
MN|mong co,mongolia,mongolian
PK|pa-ki-xtan,pakistan,pakistani
BD|bang-la-det,bangladesh,bangladeshi
LK|xri lan-ca,sri lanka,sri lankan
NP|ne-pan,nepal,nepalese
VN|viet nam,vietnam,vietnamese
OM|oman,omani
RO|romania,romanian,rumani
GR|greece,greek,hy lap
CL|chile,chilean,chi le
PE|peru,peruvian
CO|colombia,colombian,co-lom-bi-a
SK|slovakia,slovak,slovak republic,xlovakia
SI|slovenia,slovenian,slovene,xlovenia
BG|bulgaria,bulgarian,bungari
BY|belarus,belarusian,belarut
MA|morocco,moroccan,maroc,marocain
DZ|algeria,algerian,algerie,an-gie-ri
TN|tunisia,tunisian,tunisie
BN|brunei,bruneian,brunei darussalam
KW|kuwait,kuwaiti,co-oet
JO|jordan,jordanian
LB|lebanon,lebanese,liban,li bang
IQ|iraq,iraqi,irac
SY|syria,syrian,xi ri
YE|yemen,yemeni
BH|bahrain,bahraini
HR|croatia,croatian
RS|serbia,serbian,xec-bi-a
BA|bosnia and herzegovina,bosnian,bosnia
MK|north macedonia,macedonian
AL|albania,albanian
LT|lithuania,lithuanian,litva,lit-va
LV|latvia,latvian,lat-vi-a
EE|estonia,estonian
IS|iceland,icelandic,ai xo len
LU|luxembourg,luxembourger,luxembourgish,luc xam bua
MT|malta,maltese
CY|cyprus,cypriot,sip
MD|moldova,moldovan
GE|georgia,georgian,gru-di-a
AM|armenia,armenian
AZ|azerbaijan,azerbaijani
UZ|uzbekistan,uzbek
KG|kyrgyzstan,kyrgyz
TJ|tajikistan,tajik
TM|turkmenistan,turkmen
AF|afghanistan,afghan
MV|maldives,maldivian
BT|bhutan,bhutanese
TL|timor-leste,east timor,timorese,dong timor
PG|papua new guinea,papua new guinean
FJ|fiji,fijian
VE|venezuela,venezuelan
UY|uruguay,uruguayan
PY|paraguay,paraguayan
BO|bolivia,bolivian
EC|ecuador,ecuadorian
PA|panama,panamanian
CR|costa rica,costa rican
GT|guatemala,guatemalan
DO|dominican republic,dominican
JM|jamaica,jamaican
ET|ethiopia,ethiopian
TZ|tanzania,tanzanian
UG|uganda,ugandan
MZ|mozambique,mozambican
AO|angola,angolan,ang-go-la
SN|senegal,senegalese
CM|cameroon,cameroonian,cameroun
CI|ivory coast,ivorian,cote d'ivoire
SD|sudan,sudanese
LY|libya,libyan
ZW|zimbabwe,zimbabwean
MG|madagascar,malagasy"""
# tên nước viết đủ dấu, để trả về chữ đúng khi OCR đọc hỏng dấu ("Thuy Điển")
SPELLED = {fold(n): n for n in ("Nhật Bản|Hàn Quốc|Triều Tiên|Trung Quốc|Hoa Kỳ|Thụy Điển|Thụy Sĩ|Bồ Đào Nha|Tây Ban Nha|Ấn Độ|Đức|Pháp|Vương quốc Anh|"
                                "Phần Lan|Đan Mạch|Bỉ|Áo|Thái Lan|Lào|Úc|Ý|Thổ Nhĩ Kỳ|Ai Cập|Mỹ").split("|")}
COUNTRY = {name: row.split("|")[0] for row in _COUNTRY_ROWS.split("\n") for name in row.split("|")[1].split(",")}
PROVINCES = ("Hà Nội|Hồ Chí Minh|Đà Nẵng|Huế|Hải Phòng|Cần Thơ|An Giang|Bà Rịa - Vũng Tàu|Bắc Giang|Bắc Kạn|Bạc Liêu|Bắc Ninh|Bến Tre|Bình Định|Bình Dương|"
             "Bình Phước|Bình Thuận|Cà Mau|Cao Bằng|Đắk Lắk|Đắk Nông|Điện Biên|Đồng Nai|Đồng Tháp|Gia Lai|Hà Giang|Hà Nam|Hà Tĩnh|Hải Dương|Hậu Giang|Hòa Bình|"
             "Hưng Yên|Khánh Hòa|Kiên Giang|Kon Tum|Lai Châu|Lâm Đồng|Lạng Sơn|Lào Cai|Long An|Nam Định|Nghệ An|Ninh Bình|Ninh Thuận|Phú Thọ|Phú Yên|Quảng Bình|"
             "Quảng Nam|Quảng Ngãi|Quảng Ninh|Quảng Trị|Sóc Trăng|Sơn La|Tây Ninh|Thái Bình|Thái Nguyên|Thanh Hóa|Thừa Thiên Huế|Tiền Giang|Trà Vinh|Tuyên Quang|"
             "Vĩnh Long|Vĩnh Phúc|Yên Bái").split("|")
PROVINCE = {fold(p): p for p in PROVINCES}
PROVINCE_RE = re.compile(r"\b(" + "|".join(sorted((re.escape(p).replace(r"\ ", r"\s+") for p in PROVINCE), key=len, reverse=True)) + r")\b")


def _day(d: str, m: str, y: str) -> str | None:
    d, m, y = int(d), int(m), int(y)
    return f"{y:04d}-{m:02d}-{d:02d}" if 1 <= d <= 31 and 1 <= m <= 12 and 1900 <= y <= 2100 else None


def dates(text: str) -> list[str]:
    """Mọi ngày đọc được trong một đoạn, yyyy-MM-dd, theo thứ tự; "05 đến 11 tháng 4 năm 2027" ra hai ngày."""
    t = re.sub(r"\s+", " ", fold(text))
    t = re.sub(r"(?<=\d)[oO](?=\d|\b)", "0", re.sub(r"\bl(?=\d)|(?<=\d)l\b", "1", t))
    month = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
    gap = r"\s*(?:-|–|den(?: het)?(?: ngay)?|toi(?: het)?(?: ngay)?|to|until|till)\s*(?:ngay )?"
    named = r"(gieng|hai|ba|tu|nam|sau|bay|tam|chin|muoi mot|muoi hai|muoi|chap)"
    found = []
    # hai ngày chung tháng, chung năm đứng trước để không bị mẫu một ngày ăn mất
    patterns = [
        (rf"\b(\d{{1,2}})\s*(?:thang|/|\.)\s*(\d{{1,2}}){gap}(\d{{1,2}})\s*(?:thang|/|\.)\s*(\d{{1,2}})\s*(?:nam|/|\.)\s*(\d{{4}})", lambda g: [(g[0], g[1], g[4]), (g[2], g[3], g[4])]),
        (rf"\b(\d{{1,2}}) {month}{gap}(\d{{1,2}}) {month},? (\d{{4}})", lambda g: [(g[0], MONTHS[g[1]], g[4]), (g[2], MONTHS[g[3]], g[4])]),
        (rf"\b(\d{{1,2}}){gap}(\d{{1,2}})\s*(?:thang|/|\.)\s*(\d{{1,2}})\s*(?:nam|/|\.)\s*(\d{{4}})", lambda g: [(g[0], g[2], g[3]), (g[1], g[2], g[3])]),
        (rf"\b(\d{{1,2}}){gap}(\d{{1,2}}) {month},? (\d{{4}})", lambda g: [(g[0], MONTHS[g[2]], g[3]), (g[1], MONTHS[g[2]], g[3])]),
        (rf"\b{month} (\d{{1,2}}){gap}(\d{{1,2}}),? (\d{{4}})", lambda g: [(g[1], MONTHS[g[0]], g[3]), (g[2], MONTHS[g[0]], g[3])]),
        (r"\b(\d{1,2})\s*[-/.,]\s*(\d{1,2})\s*[-/.,]\s*(\d{4})\b", lambda g: [(g[0], g[1], g[2])]),
        (r"(?<![\d/.\-])(\d{4})([-/.])(\d{1,2})\2(\d{1,2})\b", lambda g: [(g[3], g[2], g[0])]),
        (r"\b(\d{1,2}) thang (\d{1,2}),? (?:nam )?(\d{4})\b", lambda g: [(g[0], g[1], g[2])]),
        (rf"\b(?:mung )?(\d{{1,2}}) thang {named},? (?:nam )?(\d{{4}})\b", lambda g: [(g[0], LUNAR[g[1]], g[2])]),
        (rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)?[ .-]*{month},?[ -]*(\d{{4}})", lambda g: [(g[0], MONTHS[g[1]], g[2])]),
        (rf"\b{month} ?(\d{{1,2}})(?:st|nd|rd|th)?,? ?(\d{{4}})", lambda g: [(g[1], MONTHS[g[0]], g[2])]),
    ]
    taken = [False] * len(t)
    for pattern, read in patterns:
        for m in re.finditer(pattern, t):
            if any(taken[m.start():m.end()]):
                continue
            days = [_day(*map(str, d)) for d in read(m.groups())]
            if all(days):
                taken[m.start():m.end()] = [True] * (m.end() - m.start())
                found += [(m.start(), i, d) for i, d in enumerate(days)]
    return [d for _, _, d in sorted(found)]


def fix_email(text: str) -> str:
    """Email OCR đọc hỏng ký tự "@" ("asia (tass.ru", "desk Dasahi.com") thì ghép lại; không đoán được thì giữ chữ đọc được."""
    t = re.sub(r"\s*([.\-_])\s*", r"\1", " ".join(text.split())).strip(" .,;|")
    if "@" in t:
        return re.sub(r"\s*@\s*", "@", t).replace(" ", "")
    m = re.fullmatch(r"([\w.+\-]+?)\s*(?:\(2|/Q|[(\[©®]|\s[DaQ©](?=[a-z0-9]))\s*((?:[\w\-]+\.)+[a-z]{2,})", t) or \
        re.fullmatch(r"([\w.+\-]+)\s+((?:[\w\-]+\.)+[a-z]{2,})", t)
    return f"{m[1]}@{m[2]}" if m else t


def country_code(text: str | None) -> str | None:
    t = re.sub(r"[^a-z.' \-]", "", fold(text)).strip(" .")
    return COUNTRY.get(t) or COUNTRY.get(t.replace("-", " ")) or COUNTRY.get(re.sub(r"^(nuoc|cong hoa|the) ", "", t))


def provinces(*texts: str | None) -> list[str]:
    out = []
    for text in texts:
        if not text:
            continue
        folded = fold(text)
        same = len(folded) == len(text)
        for m in PROVINCE_RE.finditer(re.sub(r"\bho chi minh city\b", lambda k: "ho chi minh".ljust(len(k[0])), folded)):
            start = m.start()
            if m[1].startswith("ho") and re.search(r"\bthanh pho\s+$", folded[:start]):
                start = folded.rindex("thanh", 0, start)  # tên đủ là Thành phố Hồ Chí Minh; tỉnh khác thì bỏ chữ "tỉnh", "thành phố"
            name = " ".join(text[start:m.end()].split()) if same else PROVINCE[" ".join(m[1].split())]
            if fold(name).replace("thanh pho ", "") not in {fold(x).replace("thanh pho ", "") for x in out}:
                out.append(name)
    return out


def _props(schema: dict) -> tuple[dict, dict]:
    top = schema.get("properties") or {}
    return top, ((top.get("members") or {}).get("items") or {}).get("properties") or {}


def supports(schema: dict | None) -> bool:
    """Khuôn client gửi là khuôn tờ khai báo chí và mọi khoá đều nằm trong những khoá model này điền được."""
    if not schema:
        return False
    top, member = _props(schema)
    return {"fullName", "passportNumber"} <= set(member) and set(top) <= set(TOP_KEYS) | DERIVED and set(member) <= set(MEMBER_KEYS) | MEMBER_DERIVED


def source(messages: list[dict]) -> str:
    """Chữ tờ khai trong tin nhắn client gửi: phần giữa cặp thẻ <du_lieu> cuối cùng; không có thẻ thì cả tin nhắn cuối. Lấy cặp
    cuối vì lời nhắc của client có thể nhắc tên thẻ trong phần quy tắc, đứng trước dữ liệu."""
    text = ""
    for m in messages:
        c = m.get("content")
        text = c if isinstance(c, str) else "\n".join(p.get("text", "") for p in c or [] if p.get("type") == "text")
    end = text.rfind("</du_lieu>")
    start = text.rfind("<du_lieu>", 0, end) if end >= 0 else -1
    text = text[start + len("<du_lieu>"):end].strip() if start >= 0 else text
    return re.sub(r"^## [^\n]*\n", "", text)  # dòng đầu client ghi tên tệp ("## to-khai.pdf"), không phải chữ của giấy tờ


def mend(text: str, spans: list[dict]) -> list[dict]:
    """Vá đoạn bị thủng: hai đoạn cùng trường trên cùng một dòng, giữa chúng chỉ có vài chữ không nhãn, thì là một đoạn; đoạn dừng
    giữa một từ thì kéo tới hết từ."""
    out: list[dict] = []
    for s in spans:
        last = out[-1] if out else None
        gap = text[last["b"]:s["a"]] if last else ""
        if last and last["label"] == s["label"] and last["person"] == s["person"] and len(gap) < 16 and not re.search(r"[\n:|;,]", gap):
            last["b"], last["n"], last["p"] = s["b"], last["n"] + s["n"], last["p"] + s["p"]
        else:
            out.append(dict(s))
    for i, s in enumerate(out):
        stop = out[i + 1]["a"] if i + 1 < len(out) else len(text)
        if s["label"] in ("EMAIL", "MEMAIL") and not re.search(r"@|\.[a-z]{2,}\s*$", text[s["a"]:s["b"]]):
            # ký tự "@" đọc hỏng thành dấu cách kèm chữ lạ thì model hay dừng ở tên hộp thư, bỏ mất tên miền ngay sau đó
            tail = re.match(r"\s*-?\s*\S{0,2}\s?(?:[\w\-]+\.)+[a-z]{2,}", text[s["b"]:stop])
            s["b"] += tail.end() if tail else 0
        while s["b"] < stop and text[s["b"] - 1].isalnum() and text[s["b"]].isalnum():
            s["b"] += 1
        start = out[i - 1]["b"] if i else 0
        while s["a"] > start and text[s["a"]].isalnum() and text[s["a"] - 1].isalnum():
            s["a"] -= 1
    return out


def _clean(label: str, parts: list[str]) -> str | None:
    text = " ".join(" ".join(parts).split())
    if label in ("EMAIL", "MEMAIL"):
        return fix_email(text) or None
    if label in DATES:
        return (dates(text) or [None])[0]
    if label in ("NAT", "NAT0"):
        text = SPELLED.get(fold(text).strip(" .,;|"), text)
    if label == "GENDER" and fold(text).strip(" .,;|") in ("nu", "nam"):
        text = {"nu": "Nữ", "nam": "Nam"}[fold(text).strip(" .,;|")]
    if label == "PASS":
        # sau chữ số đầu tiên thì phần còn lại của số hộ chiếu gần như toàn số: OCR đọc 1 thành l, 0 thành O
        text = re.sub(r"(?<=\d)[lI|](?=\d|$)", "1", re.sub(r"(?<=\d)[Oo](?=\d|$)", "0", text))
    text = text.lstrip(" .,;:|)").strip(" |;:" + ("" if label in ("CONTENT", "PURPOSE") else ","))
    if label not in ("CONTENT", "PURPOSE", "AGENCY", "ADDRESS", "MADDR", "POS"):
        text = text.rstrip(".")
    return text if re.search(r"\w", text) else None


def whole_words(text: str, offsets: list, probs: list, best: list, score: list, labels: list[str]) -> tuple[list, list]:
    """Các mẩu của một từ mang chung một nhãn, là nhãn có tổng xác suất lớn nhất: khỏi cắt tên "Finch" thành "F", "in", "ch"."""
    best, score, i = list(best), list(score), 0
    while i < len(offsets):
        j = i + 1
        while j < len(offsets) and offsets[j][0] == offsets[j - 1][1] and text[offsets[j][0] - 1:offsets[j][0] + 1].isalpha():
            j += 1
        kinds = {labels[k][2:] for k in best[i:j]}
        if len(kinds) > 1:
            share = {}
            for row in probs[i:j]:
                for k, p in enumerate(row):
                    share[labels[k][2:]] = share.get(labels[k][2:], 0.0) + p
            kind = max(share, key=share.get)
            for n in range(i, j):
                same = [k for k, name in enumerate(labels) if name[2:] == kind and (n == i or name[0] != "B")]
                best[n] = max(same, key=lambda k: probs[n][k])
                score[n] = probs[n][best[n]]
        i = j
    return best, score


def _allowed(value, prop: dict):
    """Giá trị trong danh sách enum client gửi (như mã nước có trong danh mục); ngoài danh sách thì null, vì client chỉ nhận mã của nó."""
    choices = (prop or {}).get("enum")
    return value if not choices or value in choices else None


def fill(spans: list[dict], schema: dict) -> dict:
    """Các đoạn đã gắn nhãn ({label, text, new, person, score}) thành JSON theo khuôn client gửi; trường không có thì null."""
    top_props, member_props = _props(schema)
    top: dict[str, list[str]] = {}
    people: dict[int, dict[str, list[str]]] = {}
    scores: dict[int, list[float]] = {}
    ends: dict[str, int] = {}
    for s in spans:
        member = s["label"] in MEMBER_KEYS.values()
        if member and s["person"] < 0:
            continue
        box = people.setdefault(s["person"], {}) if member else top
        if s["label"] not in box:
            box[s["label"]] = [s["text"]]
        elif s["label"] in ("CONTENT", "PURPOSE", "LOCATION"):
            box[s["label"]].append(s["text"])  # đoạn dài bị ngắt trang
        elif not s["new"] and (member or s.get("at", 0) - ends.get(s["label"], 0) <= FAR):
            # ô bảng xuống dòng. Ngoài bảng thì mẩu cùng nhãn ở xa là của nơi khác, như điện thoại của cơ quan đón tiếp ở cuối tờ khai
            box[s["label"]].append(s["text"])
        else:
            continue
        if not member:
            ends[s["label"]] = s.get("at", 0) + len(s["text"])
        if member:
            scores.setdefault(s["person"], []).append(s["score"])
    value = {k: _clean(k, v) for k, v in top.items()}
    members = []
    for i in sorted(people):
        got = {k: _clean(k, v) for k, v in people[i].items()}
        if not got.get("NAME"):
            continue
        row = {key: got.get(label) for key, label in MEMBER_KEYS.items()}
        row["currentNationalityCode"], row["originalNationalityCode"] = country_code(got.get("NAT")), country_code(got.get("NAT0"))
        row["confidence"] = round(sum(scores[i]) / len(scores[i]), 2)
        members.append(row)
    span = dates(" ".join(top.get("TIME", [])))
    leader = next((m for m in members if re.search(r"(?<!pho )truong doan|head of|leader", fold(m["position"]))), members[0] if members else {})
    out = {key: value.get(label) for key, label in TOP_KEYS.items()}
    out |= {"representative": leader.get("fullName"), "position": leader.get("position"), "passportNumber": leader.get("passportNumber"),
            "startDate": span[0] if span else None, "endDate": span[-1] if len(span) > 1 else None,
            "provinces": provinces(value.get("LOCATION")) or provinces(value.get("CONTENT")),
            "members": [{k: _allowed(m.get(k), prop) for k, prop in member_props.items()} for m in members]}
    return {k: _allowed(out[k], prop) if not isinstance(out[k], list) else out[k] for k, prop in top_props.items()}


def people_only(members: list[dict], schema: dict) -> dict:
    """Khuôn client gửi, chỉ điền danh sách người (như từ các trang hộ chiếu); trường khác để trống."""
    top_props, member_props = _props(schema)
    rows = [{k: _allowed(m.get(k), prop) for k, prop in member_props.items()} for m in members]
    return {k: rows if k == "members" else [] if k == "provinces" else None for k in top_props}


class FormModel:
    """Nạp model theo thư mục, giữ một bản trong bộ nhớ, chạy trên CPU; phát hành bản mới thì nạp lại."""

    def __init__(self, device: str = "cpu"):
        self.lock, self.device, self.folder = threading.Lock(), device, None
        self.model = self.tokenizer = self.labels = self.pool = None

    @staticmethod
    def available(folder: Path | None) -> bool:
        return folder is not None and (folder / "config.json").exists()

    def _load(self, folder: Path) -> None:
        if self.folder == folder:
            return
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
        import torch
        from transformers import AutoModelForTokenClassification, AutoTokenizer
        self.torch = torch
        self.model = AutoModelForTokenClassification.from_pretrained(folder, dtype=torch.float32).to(self.device).eval()
        self.tokenizer = AutoTokenizer.from_pretrained(folder)
        self.labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
        if self.pool is None:
            from trat.threads import Pool, cpu_threads
            workers = max(1, min(4, cpu_threads() // 2))
            self.pool = Pool(workers, max(1, cpu_threads() // workers))
        self.folder = folder

    def tag(self, folder: Path, text: str) -> list[dict]:
        """Các đoạn chữ có nhãn theo thứ tự trên tờ khai; person là số thứ tự người, -1 khi đứng trước người đầu tiên."""
        with self.lock:
            self._load(folder)
            torch = self.torch
            enc = self.tokenizer(text.replace("\n", "¶"), return_offsets_mapping=True, add_special_tokens=False, verbose=False)
            ids, offsets = enc["input_ids"], enc["offset_mapping"]
            if not ids:
                return []
            body = WINDOW - 2
            starts = list(range(0, max(1, len(ids) - OVERLAP), body - OVERLAP))
            total = torch.zeros(len(ids), len(self.labels) + 1)
            count = torch.zeros(len(ids), 1)

            def read(a: int):
                row = [self.tokenizer.cls_token_id] + ids[a:a + body] + [self.tokenizer.sep_token_id]
                with torch.inference_mode():
                    return self.model(input_ids=torch.tensor([row], device=self.device)).logits[0, 1:-1].float().cpu()

            # tờ khai dài chia thành nhiều cửa sổ, mỗi cửa sổ vài nhân, chạy cùng lúc
            many = self.device == "cpu" and len(starts) > 1
            for a, z in zip(starts, self.pool.map(read, starts) if many else map(read, starts)):
                total[a:a + len(z)] += z
                count[a:a + len(z)] += 1
        total /= count
        probs = total[:, :-1].softmax(-1)
        score, best = probs.max(-1)
        best, score = whole_words(text, offsets, probs.tolist(), best.tolist(), score.tolist(), self.labels)
        begins = (total[:, -1] > 0).tolist()
        spans, person = [], -1
        for (a, b), k, p, begin in zip(offsets, best, score, begins):
            if begin:
                person += 1
            label = self.labels[k]
            if label == "O" or b <= a:
                spans.append(None)
                continue
            last = spans[-1] if spans else None
            if last and last["label"] == label[2:] and label[0] == "I" and last["person"] == person:
                last["b"], last["n"], last["p"] = b, last["n"] + 1, last["p"] + p
            else:
                spans.append({"label": label[2:], "a": a, "b": b, "new": int(label[0] == "B"), "person": person, "n": 1, "p": p})
        return [{"label": s["label"], "text": text[s["a"]:s["b"]], "new": s["new"], "person": s["person"], "score": s["p"] / s["n"], "at": s["a"]}
                for s in mend(text, [s for s in spans if s])]
