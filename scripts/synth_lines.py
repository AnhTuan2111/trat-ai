"""Sinh ảnh dòng chữ cho những thứ dữ liệu train của trat-ocr gần như không có, ghi thành bộ .bin, .tsv của scripts/train_lite.py.

    python -m scripts.synth_lines form 60000 <thư mục ra>/form
    python -m scripts.synth_lines rare 30000 <thư mục ra>/rare --words <train.tsv>
    python -m scripts.synth_lines mrz 25000 <thư mục ra>/mrz --ocrb <thư mục phông ocr-b-outline>

form   dòng của tờ khai: email, số điện thoại quốc tế, trang web, số hộ chiếu, tên người nước ngoài, nhãn song ngữ. Đếm ngày
       24/12/2026 thì trong 341.248 dòng train chỉ 660 dòng có ký tự "@", nên OCR hay đọc mất phần tên miền của email.
rare   dòng có ký tự hiếm: chữ hoa mang dấu ("Ỷ", "Ẽ", "Ỡ"), "j", "z", ngoặc vuông, dấu bằng; và ký hiệu viết tắt có "Ư" như
       "BTTTT-ƯDCNTT". Từ ghép lấy từ chính chữ của tập train (--words), nên không lẫn từ lạ.
mrz    hai dòng mã máy và các dòng nhãn của trang hộ chiếu (scripts/passport_synth.py); mã máy vẽ bằng phông OCR-B. Dữ liệu cũ chỉ có
       56 dòng chứa ký tự "<", nên OCR đọc nó thành "C", "G", "6".

Mỗi dòng vẽ bằng một phông ngẫu nhiên của Windows rồi làm xấu như bản scan: thu nhỏ, mờ, hạt, bóng, nén JPEG.
"""
import argparse
import collections
import io
import os
import random
import re
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from scripts import form_synth as forms
from scripts import passport_synth

FONTS = ("times timesbd timesi timesbi arial arialbd ariali arialbi calibri calibrib calibrii cambriab cambriai tahoma tahomabd verdana verdanab "
         "segoeui segoeuib segoeuii georgia cour courbd consola pala palab trebuc trebucbd framd corbel candara constan").split()
DOMAINS = ("gmail.com yahoo.com outlook.com mofa.gov.vn hanoi.gov.vn vnexpress.net tuoitre.vn mail.ru orange.fr web.de naver.com 163.com "
           "qq.com yandex.ru abc.net.au co.uk go.jp or.kr edu.vn").split()
ENDINGS = (".com", ".org", ".net", ".vn", ".co.jp", ".co.kr", ".tv", ".fr", ".de", ".com.sg", ".gov.vn")
RARE = "ỴỵẼẲỠẴÕÈẸỶẺỸŨẰỲỖẵỎÙỄẨÉẪẳỪẶỮỡỷẮjJzZ"
SYMBOLS = "ƯDCNTT ƯĐXH TƯ BCĐTƯ KHCN&ĐT GD&ĐT LĐ-TB&XH VHTT&DL TN&MT NN&PTNT ĐUK UBKTTƯ HĐTƯ ƯPT ĐƯQT THADS PCTP QLĐĐ SXKD".split()
PLACES = ("Ỷ La,Kỳ Anh,Mỹ Đức,Sa Đéc,Pắc Nặm,Rạch Giá,Ý Yên,Ỷ Lan,Mỹ Tho,Phú Mỹ,Kẻ Sặt,Kẻ Gỗ,Vũng Tàu,Quỳ Châu,Quỳnh Lưu,Quỹ Nhất,Thuỵ Khuê,"
          "Thụy Khuê,Thuỷ Nguyên,Lũng Cú,Mỗ Lao,Đỗ Động,Ỷ Tý,Y Tý").split(",")
_words: dict = {}
forms.noise = lambda text, rng: text  # form_synth trộn lỗi OCR vào chữ để dạy trat-form; ở đây cần chữ sạch để vẽ


def email() -> str:
    domain = random.choice(DOMAINS) if random.random() < 0.5 else \
        forms.slug(random.choice(forms.REAL + forms.BRAND))[:random.randint(3, 14)] + random.choice(ENDINGS)
    return re.sub(r"(?<=[a-z])\.(?=[a-z]+@)", lambda m: random.choice("._-."), forms.email(forms.human(random.choice(forms.COUNTRIES)), domain), count=1)


def form_text() -> str:
    k, country = random.random(), random.choice(forms.COUNTRIES)
    if k < 0.12:
        return email()
    if k < 0.34:
        return random.choice(["Email: ", "E-mail: ", "Email/E-mail: ", "Thư điện tử: ", "Thư điện tử/Email: ", "Hộp thư: ", "Liên hệ: "]) + email() + \
            random.choice(["", "", "", " - " + email(), "; " + email(), ", ĐT: " + forms.phone(country)])
    if k < 0.50:
        return random.choice(["Điện thoại: ", "Tel: ", "Điện thoại/Tel: ", "ĐT: ", "Mobile: "]) + forms.phone(country) + \
            random.choice(["  Fax: " + forms.phone(country), "", " Email: " + email(), "   Email: " + email(),
                           "  Fax/Facsimile: " + forms.phone(country) + " Email: " + email()])
    if k < 0.55:
        return random.choice(["Website: ", "", "Trang web: "]) + random.choice(["www.", "https://", "http://www."]) + email().split("@")[1] + \
            random.choice(["", "/", "/vi/tin-tuc", f"/news?id={random.randint(1, 999)}"])
    if k < 0.62:
        return random.choice(["Số hộ chiếu/Passport number: ", "Hộ chiếu số ", "Passport No. ", ""]) + forms.passport() + \
            random.choice(["", " ngày cấp " + forms.show(forms.day(2015, 2026), "vi")])
    lines = [line for line in forms.make()["text"].split("\n") if 4 <= len(line) <= 115]
    return random.choice(lines) if lines else email()


def rare_text() -> str:
    r, day = random.random(), "%d tháng %d năm %d" % (random.randint(1, 28), random.randint(1, 12), random.randint(2006, 2027))
    if r < 0.42:
        key = random.choice(_words["keys"])
        words = [random.choice(_words["all"]) for _ in range(random.randint(1, 6))]
        words.insert(random.randint(0, len(words)), random.choice(_words["by"][key]))
        text = " ".join(words)
        return text.upper() if key.isupper() or random.random() < 0.4 else text.title() if random.random() < 0.3 else text.capitalize()
    if r < 0.62:
        return random.choice(_words["lines"]).upper()[:90]
    if r < 0.72:
        return f"Số: {random.randint(1, 4999)}/{random.choice(['QĐ', 'TB', 'CV', 'BC', 'KH', 'TTr'])}-{random.choice(SYMBOLS)}" + random.choice(["", " ngày " + day])
    if r < 0.84:
        return random.choice(["phường ", "xã ", "huyện ", "Ủy ban nhân dân phường ", "UBND xã ", ""]) + random.choice(PLACES) + \
            random.choice(["", ", ngày " + day, ", thành phố " + random.choice(PLACES), " có ý kiến như sau:"])
    if r < 0.92:
        return random.choice(_words["lines"])[:60] + random.choice([" [1]", " = 100%", " (*)", " * ", " #2", " 1/2", " > 5", " - $25", " 'đặc biệt'"])
    return forms.human(random.choice(forms.COUNTRIES)) + random.choice(["", ", " + forms.human(random.choice(forms.COUNTRIES))])


def load_words(path: str) -> None:
    lines = [line.rstrip("\n").split("\t", 2)[2] for line in open(path, encoding="utf-8")]
    seen = collections.Counter(w.lower() for line in lines for w in re.findall(r"[^\W\d_]+", line))
    words = [w for w, n in seen.items() if n >= 8 and len(w) < 8]
    by = collections.defaultdict(list)
    for w in words:
        for c in set(w):
            by[c].append(w)
            by[c.upper()].append(w)
    _words.update(all=words, by=dict(by), keys=[c for c in RARE if by[c]], lines=lines[::9])


def setup(words: str | None, ocrb: str | None) -> None:
    if words:
        load_words(words)
    if ocrb:
        _words["ocrb"] = [str(p) for p in Path(ocrb).rglob("*.otf")] * 3 + [f"C:/Windows/Fonts/{n}.ttf" for n in ("consola", "lucon", "cour", "courbd")]


def draw(job: tuple) -> tuple | None:
    kind, seed = job
    random.seed(seed)
    np.random.seed(seed % 2 ** 31)
    text = " ".join({"form": form_text, "rare": rare_text, "mrz": passport_synth.line}[kind]().split())
    if len(text) < 3:
        return None
    code = len(text) == 44 and "<" in text
    font = ImageFont.truetype(random.choice(_words["ocrb"]) if code else f"C:/Windows/Fonts/{random.choice(FONTS)}.ttf", random.randint(26, 46))
    x0, y0, x1, y1 = font.getbbox(text)
    pad = random.randint(2, 9)
    w, h = x1 - x0 + 2 * pad + random.randint(0, 12), y1 - y0 + 2 * random.randint(1, 7)
    paper, ink = random.randint(215, 255), random.randint(0, 85)
    im = Image.new("L", (w, h), paper)
    ImageDraw.Draw(im).text((pad - x0, (h - (y1 - y0)) // 2 - y0), text, font=font, fill=ink)
    if random.random() < 0.12:
        ImageDraw.Draw(im).line((pad, h - 2, w - pad, h - 2), fill=ink + 40, width=1)
    if random.random() < 0.4:
        im = im.rotate(random.uniform(-0.7, 0.7), resample=Image.BICUBIC, fillcolor=paper)
    if random.random() < 0.5:
        s = random.uniform(0.38, 0.9)
        im = im.resize((max(8, int(w * s)), max(10, int(h * s))), Image.BILINEAR)
    if random.random() < 0.45:
        im = im.filter(ImageFilter.GaussianBlur(random.uniform(0.3, 1.1)))
    a = np.asarray(im, np.float32)
    if random.random() < 0.6:
        a = a + np.random.normal(0, random.uniform(2, 14), a.shape)
    if random.random() < 0.25:
        a = a * np.linspace(random.uniform(0.75, 1), random.uniform(0.75, 1), a.shape[1])[None]
    if random.random() < 0.1:
        a = np.where(a > random.randint(120, 170), 255, a * 0.5)
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))
    width, out = max(8, min(1200, round(im.width * 40 / im.height))), io.BytesIO()
    im.resize((width, 40), Image.LANCZOS).save(out, "JPEG", quality=random.randint(55, 92))
    return out.getvalue(), width, text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=["form", "rare", "mrz"])
    parser.add_argument("count", type=int)
    parser.add_argument("out", type=Path, help="đường dẫn bỏ đuôi, ghi ra .bin và .tsv")
    parser.add_argument("--words", help="train.tsv của bộ train, lấy từ cho kiểu rare")
    parser.add_argument("--ocrb", help="thư mục chứa phông OCR-B, cho kiểu mrz")
    parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if args.kind == "rare" and not args.words or args.kind == "mrz" and not args.ocrb:
        parser.error("kiểu rare cần --words, kiểu mrz cần --ocrb")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    start, count = args.seed * 10 ** 7, 0
    with Pool(max(1, (os.cpu_count() or 2) // 2), initializer=setup, initargs=(args.words, args.ocrb)) as pool, \
            open(f"{args.out}.bin", "wb") as images, open(f"{args.out}.tsv", "w", encoding="utf-8", newline="\n") as table:
        for row in pool.imap(draw, ((args.kind, s) for s in range(start, start + args.count)), chunksize=100):
            if row:
                images.write(row[0])
                table.write(f"{len(row[0])}\t{row[1]}\t{row[2]}\n")
                count += 1
    print(f"{count} dòng ở {args.out}.bin")


if __name__ == "__main__":
    main()
