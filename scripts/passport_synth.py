"""Hộ chiếu giả: thông tin một người, hai dòng mã máy (MRZ) theo ICAO 9303, các dòng nhãn song ngữ, và ảnh trang có ảnh thẻ.

    python -m scripts.passport_synth 12 <thư mục ra> --font <ocrb10.otf>

Tên, số, ngày đều bịa. Dùng để sinh dòng chữ train OCR (scripts/synth_lines.py, kiểu mrz) và để thử phần đọc hộ chiếu của trat-form
(trat/passport.py). Trang vẽ ra không giống mẫu hộ chiếu của nước nào, chỉ giống ở chỗ có những trường gì và nhãn viết ra sao.
"""
import argparse
import json
import random
import re
import unicodedata
from pathlib import Path

from scripts import form_synth as forms

CODE3 = {"JP": "JPN", "KR": "KOR", "CN": "CHN", "FR": "FRA", "DE": "D", "GB": "GBR", "US": "USA", "AU": "AUS", "RU": "RUS", "SG": "SGP", "TH": "THA", "LA": "LAO",
         "KH": "KHM", "IN": "IND", "IT": "ITA", "ES": "ESP", "NL": "NLD", "SE": "SWE", "PL": "POL", "BR": "BRA", "CA": "CAN", "CU": "CUB", "ID": "IDN", "MY": "MYS",
         "PH": "PHL", "CH": "CHE", "BE": "BEL", "VN": "VNM"}
MONTHS = "JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split()
FRENCH = "JAN FÉV MARS AVR MAI JUIN JUIL AOÛT SEPT OCT NOV DÉC".split()


def plain(text: str) -> str:
    text = text.replace("ü", "ue").replace("ö", "oe").replace("ä", "ae").replace("ß", "ss").replace("Đ", "D").replace("đ", "d")
    return re.sub(r"[^A-Z ]", " ", "".join(c for c in unicodedata.normalize("NFD", text) if not unicodedata.combining(c)).upper())


def check(text: str) -> str:
    """Số kiểm tra của ICAO 9303: chữ số giữ nguyên, A là 10 tới Z là 35, "<" là 0, nhân lần lượt 7, 3, 1 rồi lấy dư cho 10."""
    value = [0 if c == "<" else int(c) if c.isdigit() else ord(c) - 55 for c in text]
    return str(sum(v * (7, 3, 1)[i % 3] for i, v in enumerate(value)) % 10)


def person() -> dict:
    country = random.choice([c for c in forms.COUNTRIES if c[3] in CODE3])
    issue = forms.day(2016, 2026)
    return {"surname": forms.pick(country[6]), "given": forms.pick(country[7]) + (" " + forms.pick(country[7]) if random.random() < 0.3 else ""),
            "country": country, "code3": CODE3[country[3]], "number": forms.passport().upper()[:9], "sex": random.choice("MF"),
            "dob": forms.day(1955, 2003), "issue": issue, "expiry": (issue[0], issue[1], issue[2] + random.choice([5, 10, 10]))}


def mrz(p: dict) -> tuple[str, str]:
    short = lambda d: f"{d[2] % 100:02d}{d[1]:02d}{d[0]:02d}"
    names = "<<".join("<".join(plain(p[k]).split()) for k in ("surname", "given"))
    first = f"P{random.choice('<<<<<<NPE')}{p['code3']:<3}{names}".replace(" ", "<")[:44].ljust(44, "<")
    number, optional = p["number"].ljust(9, "<"), ("".join(random.choice("0123456789") for _ in range(random.choice([0, 0, 0, 9, 13])))).ljust(14, "<")
    a, b, c = number + check(number), short(p["dob"]) + check(short(p["dob"])), short(p["expiry"]) + check(short(p["expiry"]))
    d = optional + (check(optional) if optional.strip("<") else random.choice("<0"))
    return first, f"{a}{p['code3']:<3}".replace(" ", "<") + b + p["sex"] + c + d + check(a + b + c + d)


def written(d: tuple, style: int) -> str:
    a, m, y = d
    return [f"{a:02d} {MONTHS[m - 1]} {y}", f"{a:02d} {MONTHS[m - 1]}/{FRENCH[m - 1]} {y}", f"{a:02d}/{m:02d}/{y}", f"{a:02d}.{m:02d}.{y}", f"{a:02d} {m:02d} {y}",
            f"{a:02d} {MONTHS[m - 1]} / {MONTHS[m - 1]} {y % 100:02d}", f"{y}.{m:02d}.{a:02d}", f"{a:02d}-{m:02d}-{y}"][style]


LABELS = {
    "surname": ["Surname", "Surname/Nom", "Surname / Nom", "Nom/Surname", "Name/Surname/Nom", "SURNAME", "Family name"],
    "given": ["Given names", "Given Names/Prénoms", "Given names / Prénoms", "Prénoms/Given names", "Vornamen/Given names/Prénoms", "GIVEN NAMES", "Given name"],
    "nation": ["Nationality", "Nationality/Nationalité", "Nationality / Nationalité", "Staatsangehörigkeit/Nationality/Nationalité", "NATIONALITY", "Nationalité/Nationality"],
    "dob": ["Date of birth", "Date of birth/Date de naissance", "Date of birth / Date de naissance", "Geburtstag/Date of birth", "DATE OF BIRTH", "Date de naissance/Date of birth"],
    "sex": ["Sex", "Sex/Sexe", "Sex / Sexe", "SEX", "Sexe/Sex"],
    "number": ["Passport No.", "Passport No./No. du Passeport", "Passport number", "Passport No./Passeport N°", "PASSPORT NO.", "Passport no."],
    "issue": ["Date of issue", "Date of issue/Date de délivrance", "Date of issue / Date de délivrance", "DATE OF ISSUE", "Date de délivrance/Date of issue"],
    "expiry": ["Date of expiry", "Date of expiry/Date d'expiration", "Date of expiration", "Date of expiry / Date d'expiration", "DATE OF EXPIRY", "Valid until"],
}


def fields(p: dict) -> list[tuple[str, str, str]]:
    """(khoá, nhãn, giá trị) theo thứ tự hay gặp trên trang."""
    k, style = random.randrange(5), random.randrange(8)
    nation = random.choice([p["country"][2], p["country"][1], p["code3"]]).upper()
    value = {"surname": p["surname"].upper(), "given": p["given"].upper(), "nation": nation, "dob": written(p["dob"], style), "sex": random.choice([p["sex"], p["sex"], p["sex"] + "/" + p["sex"]]),
             "number": p["number"], "issue": written(p["issue"], style), "expiry": written(p["expiry"], style)}
    return [(key, LABELS[key][k], value[key]) for key in ("number", "surname", "given", "nation", "dob", "sex", "issue", "expiry")]


def line() -> str:
    """Một dòng chữ có thể gặp trên trang hộ chiếu, phần lớn là mã máy."""
    p = person()
    if random.random() < 0.62:
        return random.choice(mrz(p))
    _, label, value = random.choice(fields(p))
    return random.choice([label, value, value, f"{label} {value}", f"{label}: {value}", f"{value} {written(p['expiry'], 0)}"])


def page(p: dict, font: str):
    from PIL import Image, ImageDraw, ImageFont
    w, h = 1240, 880
    im = Image.new("RGB", (w, h), (random.randint(225, 245), random.randint(228, 245), random.randint(225, 245)))
    d = ImageDraw.Draw(im)
    for i in range(0, w + h, 26):  # nền vân chéo như giấy in bảo an
        d.line((i, 0, i - h, h), fill=(205, 215, 225), width=1)
    f = lambda size, name="arial": ImageFont.truetype(f"C:/Windows/Fonts/{name}.ttf", size)
    d.rectangle((50, 190, 370, 610), fill=(170, 175, 185))
    d.ellipse((140, 260, 280, 430), fill=(120, 110, 105))
    d.text((50, 40), random.choice(["PASSPORT", "PASSEPORT / PASSPORT", "REISEPASS PASSPORT PASSEPORT"]), font=f(40, "arialbd"), fill=(40, 50, 90))
    d.text((720, 48), p["country"][1].upper(), font=f(34, "arialbd"), fill=(40, 50, 90))
    d.text((420, 120), "Type/Type", font=f(18), fill=(70, 80, 110))
    d.text((420, 142), "P", font=f(28, "arialbd"), fill=(20, 20, 20))
    d.text((560, 120), random.choice(["Code", "Country code", "Code of issuing State"]), font=f(18), fill=(70, 80, 110))
    d.text((560, 142), p["code3"], font=f(28, "arialbd"), fill=(20, 20, 20))
    rows = dict((k, (label, value)) for k, label, value in fields(p))
    spots = {"number": (860, 120), "surname": (420, 200), "given": (420, 276), "nation": (420, 352), "dob": (420, 428), "sex": (860, 428), "issue": (420, 504), "expiry": (420, 580)}
    if random.random() < 0.5:
        spots |= {"issue": (420, 504), "expiry": (860, 504)}
    for key, (x, y) in spots.items():
        d.text((x, y), rows[key][0], font=f(18), fill=(70, 80, 110))
        d.text((x, y + 22), rows[key][1], font=f(28, "arialbd"), fill=(20, 20, 20))
    d.text((92, 500), "SPECIMEN", font=f(44, "arialbd"), fill=(200, 60, 60))
    code = ImageFont.truetype(font, 43)
    code = ImageFont.truetype(font, int(43 * 1130 / code.getlength("<" * 44)))
    for i, text in enumerate(mrz(p)):
        d.text((50, 720 + 62 * i), text, font=code, fill=(15, 15, 15))
    return im


def main() -> None:
    from PIL import ImageFilter
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("count", type=int)
    parser.add_argument("out", type=Path)
    parser.add_argument("--font", required=True, help="phông OCR-B, như ocrb10.otf của gói ocr-b-outline trên CTAN")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    random.seed(args.seed)
    args.out.mkdir(parents=True, exist_ok=True)
    truth = {}
    iso = lambda d: f"{d[2]}-{d[1]:02d}-{d[0]:02d}"
    for i in range(args.count):
        p = person()
        im = page(p, args.font).rotate(random.uniform(-2, 2), expand=True, fillcolor=(120, 115, 110)).filter(ImageFilter.GaussianBlur(random.uniform(0, 1.1)))
        im.save(args.out / f"pp{i:02d}.jpg", quality=random.randint(60, 90))
        truth[f"pp{i:02d}"] = {"fullName": f"{p['surname']} {p['given']}".upper(), "passportNumber": p["number"], "dateOfBirth": iso(p["dob"]), "gender": p["sex"],
                               "currentNationalityCode": p["country"][3], "passportIssueDate": iso(p["issue"]), "passportExpiryDate": iso(p["expiry"])}
    (args.out / "truth.json").write_text(json.dumps(truth, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
