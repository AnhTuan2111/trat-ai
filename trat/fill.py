"""Ghi số và ngày ban hành vào văn bản (issue #52).

Văn thư cấp số xong thì ghi số và ngày vào các chỗ trống in sẵn trên văn bản: "Số: …/QĐ-UBND", "Hà Nội, ngày … tháng …
năm 20…". Model tìm vùng ký (trat.signnet) trả ô NUMBER, DATE theo phần trăm trang; module này lấy ô đó để tìm hàng chữ
chứa nó, rồi tách hàng thành từng chỗ trống: số, ký hiệu in còn dở, địa danh, ngày, tháng, năm. Chữ in sẵn ("Số:",
"ngày", "tháng", "năm", phần "BC-" của ký hiệu, "20" của năm) giữ nguyên; chỉ chỗ trống được ghi.

Chữ ghi vào cùng phông, cỡ, kiểu, màu với chữ in trên hàng đó (đọc từ PDF; bản scan thì theo Nghị định 30/2020/NĐ-CP:
Times New Roman, dòng số đứng, dòng ngày nghiêng, màu đen) và đặt trên cùng đường chân chữ với các ký tự in sẵn bên
cạnh. Số, ngày dưới 10 và tháng 1, 2 được thêm số 0 theo Nghị định 30. Ghi lên PDF thì vẽ ô trắng phủ dấu chấm rồi viết
chữ mới (PDF đã ký số thì ghi nối cuối tệp); ghi lên ảnh thì vẽ bằng Pillow.

Văn bản không có dòng số hay dòng ngày thì đặt cả dòng ở chỗ Nghị định 30 quy định để người dùng kéo tới chỗ cần ghi;
toạ độ chỗ đó là trung vị trên golden dataset của trat-sign-layout (`python -m scripts.fill_defaults`,
trat/fill_defaults.json). Mọi khung tính theo phần trăm trang, gốc trên trái, như trường zones của trat-sign-layout.
"""
import ctypes
import json
import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from trat import ROOT

FONTS = ROOT / "trat" / "fonts"
DEFAULTS_PATH = ROOT / "trat" / "fill_defaults.json"
KINDS = ("NUMBER", "DATE")
NĐ30_SIZE = 13.0  # cỡ chữ dòng số, dòng ngày theo Nghị định 30 (dòng ngày cho phép 13-14)
MIN_SIZE = 8.0  # chữ dài quá ô thì thu nhỏ tới cỡ này, quá nữa thì báo kéo rộng ô
SPACE = 0.55  # bề rộng một dấu cách cỡ 13 trên trang A4, phần trăm bề rộng trang
BLANK = re.compile(r"[\s.…_·,\-/]*")
# chữ viết tắt tên loại văn bản (Nghị định 30, Phụ lục III), để so với ký hiệu sau "/"
TYPE_ABBR = {"Nghị quyết": "NQ", "Quyết định": "QĐ", "Chỉ thị": "CT", "Quy chế": "QC", "Quy định": "QYĐ",
             "Thông cáo": "TC", "Thông báo": "TB", "Hướng dẫn": "HD", "Chương trình": "CTr", "Kế hoạch": "KH",
             "Phương án": "PA", "Đề án": "ĐA", "Dự án": "DA", "Báo cáo": "BC", "Biên bản": "BB", "Tờ trình": "TTr",
             "Hợp đồng": "HĐ", "Công điện": "CĐ", "Bản ghi nhớ": "BGN", "Bản thỏa thuận": "BTT", "Giấy ủy quyền": "GUQ",
             "Giấy mời": "GM", "Giấy giới thiệu": "GGT", "Giấy nghỉ phép": "GNP", "Phiếu gửi": "PG",
             "Phiếu chuyển": "PC", "Phiếu báo": "PB"}


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def defaults() -> dict:
    """Chỗ đặt mặc định khi model không tìm ra ô (scripts/fill_defaults.py): slot là ô trống, line là cả dòng."""
    if DEFAULTS_PATH.exists():
        return json.loads(DEFAULTS_PATH.read_text(encoding="utf-8"))
    # chưa chạy script thì lấy vị trí theo sơ đồ Nghị định 30: dòng số dưới tên cơ quan ở cột trái, dòng ngày dưới
    # Quốc hiệu, Tiêu ngữ ở cột phải
    return {"slot": {"NUMBER": [22.0, 12.4, 26.0, 13.9], "DATE": [64.6, 12.6, 74.9, 14.1]},
            "line": {"NUMBER": [15.0, 12.4, 33.0, 13.9], "DATE": [50.0, 12.6, 88.0, 14.1]}}


# ---- hàng chữ của trang

@dataclass
class Word:
    text: str
    box: list[float]
    xs: list[tuple[float, float]] | None = None  # khoảng x của từng ký tự (lớp text PDF), phần trăm trang


@dataclass
class Row:
    """Một hàng chữ trên trang. words có khi đọc từ lớp text; OCR hay dòng hệ thống gửi chỉ có text và box cả hàng.
    font: phông của chữ trong hàng nếu đọc được từ PDF ({family, size, italic, bold, color})."""
    text: str
    box: list[float]
    words: list[Word] = field(default_factory=list)
    font: dict | None = None
    baseline: float | None = None  # đường chân chữ của hàng, phần trăm chiều cao trang
    size_pt: float | None = None  # cỡ chữ ước từ ảnh khi không có phông (bản scan)


def rows_of(pieces, gap: float = 3.0) -> list[list]:
    """Gom mẩu chữ (có .box pixel) thành hàng theo chồng nhau chiều dọc, rồi tách cột khi hai mẩu cách nhau hơn gap lần
    chiều cao chữ, như cách hệ thống dựng các dòng gửi cho trat-sign-layout."""
    rows: list[list] = []
    spans: list[list[float]] = []  # khoảng dọc của từng hàng, nới dần khi thêm mẩu
    for piece in sorted(pieces, key=lambda q: (q.box[1] + q.box[3]) / 2):
        if rows:
            # so với cả hàng chứ không với mẩu vừa thêm: dấu chấm, gạch nối nằm thấp hơn chữ, so với mẩu ngay trước
            # (một gạch nối) thì không chồng nhau và bị tách thành hàng riêng
            top, bottom = spans[-1]
            overlap = min(bottom, piece.box[3]) - max(top, piece.box[1])
            if overlap > 0.5 * min(bottom - top, piece.box[3] - piece.box[1]):
                rows[-1].append(piece)
                spans[-1] = [min(top, piece.box[1]), max(bottom, piece.box[3])]
                continue
        rows.append([piece])
        spans.append([piece.box[1], piece.box[3]])
    lines = []
    for row in rows:
        row.sort(key=lambda q: q.box[0])
        height = max(q.box[3] - q.box[1] for q in row)
        current = [row[0]]
        for a, b in zip(row, row[1:]):
            if b.box[0] - a.box[2] > gap * height:
                lines.append(current)
                current = []
            current.append(b)
        lines.append(current)
    return lines


def pct(box, width: float, height: float) -> list[float]:
    return [round(box[0] * 100 / width, 2), round(box[1] * 100 / height, 2),
            round(box[2] * 100 / width, 2), round(box[3] * 100 / height, 2)]


def text_rows(pieces, width: int, height: int, fonts: list[dict] | None = None) -> list[Row]:
    """Hàng chữ từ mẩu chữ lớp text (trat.pdf_text.pieces, pixel của ảnh trang). fonts: phông từng ký tự (char_fonts),
    để gán cho mỗi hàng phông chiếm nhiều ký tự nhất."""
    out = []
    for row in rows_of(pieces):
        words = [Word(nfc(q.text), pct(q.box, width, height),
                      [(a * 100 / width, b * 100 / width) for a, b in q.xs] if q.xs and len(q.xs) == len(nfc(q.text)) else None)
                 for q in row]
        box = [min(w.box[0] for w in words), min(w.box[1] for w in words), max(w.box[2] for w in words),
               max(w.box[3] for w in words)]
        # pdf_text tách từ khi hai ký tự cách nhau hơn 0,3 chiều cao chữ, nên "QĐ-TĐC", "20…" có khi thành hai mẩu;
        # chỉ chèn dấu cách khi khoảng hở rộng như một dấu cách thật
        tall = max(q.box[3] - q.box[1] for q in row)
        text = row[0].text
        for a, b in zip(row, row[1:]):
            text += (" " if b.box[0] - a.box[2] > 0.22 * tall else "") + b.text
        out.append(Row(nfc(text), box, words, row_font(fonts, box) if fonts else None,
                       row_baseline(fonts, box) if fonts else box[3] - 0.22 * (box[3] - box[1])))
    return out


def dedupe_rows(rows: list[Row]) -> list[Row]:
    """Hai dải OCR chồng nhau (quanh ô số và quanh ô ngày cùng hàng) đọc cùng một dòng hai lần, có khi ra hai chữ khác
    nhau. Giữ một bản cho mỗi dòng: bản có khung từng từ, không thì bản dài hơn. Trả theo thứ tự trên trang."""
    def same(a: Row, b: Row) -> bool:
        h = min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
        w = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0])
        return h > 0.6 * min(a.box[3] - a.box[1], b.box[3] - b.box[1]) and w > 0.5 * min(a.box[2] - a.box[0], b.box[2] - b.box[0])
    keep: list[Row] = []
    for row in sorted(rows, key=lambda r: (-bool(r.words), -len(r.text))):
        if not any(same(row, k) for k in keep):
            keep.append(row)
    return sorted(keep, key=lambda r: (r.box[1], r.box[0]))


def line_rows(lines: list[dict]) -> list[Row]:
    """Hàng chữ từ dòng hệ thống gửi cho trat-sign-layout ({text, box theo phần trăm, size})."""
    out = []
    for line in lines:
        text, box = nfc(str(line.get("text") or "")), line.get("box")
        if text.strip() and box and len(box) == 4:
            size = line.get("size")
            font = {"family": "Times New Roman", "size": float(size), "italic": None, "bold": None, "color": None} if size else None
            b = [float(v) for v in box]
            # khung dòng hệ thống gửi ôm từ đỉnh chữ tới chân chữ g, y; đường chân chữ cách đáy chừng 1/5 chiều cao
            out.append(Row(text, b, [], font, b[3] - 0.2 * (b[3] - b[1])))
    return out


def ocr_rows(lines: list[dict], width: int, height: int, image: Image.Image | None = None) -> list[Row]:
    """Hàng chữ từ dòng OCR ({text, box pixel}). Có ảnh thì tách khung từng từ theo khoảng trắng giữa các chữ (ink_words),
    để cắt ô số, ô ngày chính xác hơn ước theo tỉ lệ ký tự."""
    out = []
    for line in lines:
        text = nfc(line.get("text", "")).strip()
        if not text:
            continue
        row = Row(text, pct(line["box"], width, height))
        if image is not None:
            row.baseline, row.size_pt = ink_baseline(image, line["box"])
            boxes = ink_words(image, line["box"], len(text.split()))
            # mỗi ký tự rộng chừng nhau, nên từ nào rộng trên mỗi ký tự gấp 2,5 lần từ khác là tách sai (số viết tay dính
            # sát chữ "Số:" thành một mẩu); khi đó bỏ, ước theo tỉ lệ ký tự
            if boxes:
                per = [(b[2] - b[0]) / max(len(t), 1) for t, b in zip(text.split(), boxes)]
                if max(per) <= 2.5 * min(per):
                    row.words = [Word(t, pct(b, width, height)) for t, b in zip(text.split(), boxes)]
        out.append(row)
    return out


def ink_baseline(image: Image.Image, box) -> tuple[float | None, float | None]:
    """Đường chân chữ (phần trăm trang) và cỡ chữ (pt) của một dòng chữ trên ảnh. Chân chữ là hàng ảnh thấp nhất còn
    nhiều mực: phần thò xuống của g, y, dấu nặng chỉ có vài nét nên ít mực. Cỡ chữ ước từ khoảng đỉnh mực tới chân chữ,
    chừng 0,95 cỡ chữ vì chữ hoa tiếng Việt có dấu nằm cao hơn đỉnh chữ hoa; ép trong 10-15 pt, coi trang rộng 210 mm như khổ A4."""
    import numpy as np
    x0, y0, x1, y1 = (round(v) for v in box)
    gray = np.asarray(image.convert("L").crop((x0, y0, x1, y1)))
    if gray.size == 0:
        return None, None
    ink = (gray < 150).sum(axis=1)
    if ink.max() == 0:
        return None, None
    rows = np.nonzero(ink >= 0.3 * ink.max())[0]
    top = int(np.nonzero(ink > 0)[0][0])
    base = int(rows[-1]) + 1
    dpi = image.width / (210 / 25.4) if image.width < image.height else image.width / (297 / 25.4)
    size = round((base - top) / 0.95 * 72 / dpi * 2) / 2
    return round((y0 + base) * 100 / image.height, 2), min(15.0, max(10.0, size))


def ink_runs(image: Image.Image, box: list[float]) -> list[list[float]]:
    """Các cụm mực trong một khung (phần trăm trang): cột liền nhau có mực là một cụm, kèm đỉnh và đáy mực của cụm.
    Trả khung từng cụm theo phần trăm trang."""
    import numpy as np
    w, h = image.size
    x0, y0, x1, y1 = (round(box[0] * w / 100), round(box[1] * h / 100), round(box[2] * w / 100), round(box[3] * h / 100))
    gray = np.asarray(image.convert("L").crop((x0, y0, x1, y1)))
    if gray.size == 0:
        return []
    ink = gray < 150
    cols = ink.any(axis=0)
    out, start = [], None
    for i, on in enumerate([*cols, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            rows = np.nonzero(ink[:, start:i].any(axis=1))[0]
            out.append([(x0 + start) * 100 / w, (y0 + rows[0]) * 100 / h, (x0 + i) * 100 / w, (y0 + rows[-1] + 1) * 100 / h])
            start = None
    return out


def erase_boxes(image: Image.Image, slot_box: list[float], row_box: list[float], dots_only: bool) -> list[list[float]]:
    """Chỗ cần xoá trên ảnh trước khi ghi: các cụm mực nằm trọn trong ô. Hàng đọc bằng OCR không có toạ độ từng ký tự
    nên ô chỉ là ước, phủ cả hình chữ nhật thì có khi xoá mất một nét của chữ "tháng", "năm" in sẵn bên cạnh; chỉ xoá
    cụm nằm trọn trong ô thì chữ in sẵn lấn vào ô vẫn còn. Ô còn trống thì chỉ xoá cụm thấp (dấu chấm, gạch dưới)."""
    tall = row_box[3] - row_box[1]
    out = []
    # đọc cụm mực trên dải rộng hơn ô, để chữ in sẵn lấn một phần vào ô vẫn là một cụm, không bị cắt thành mẩu nhỏ
    # trông như dấu chấm
    for r in ink_runs(image, [slot_box[0] - 2, row_box[1] - 0.2, slot_box[2] + 2, row_box[3] + 0.2]):
        inside = r[0] >= slot_box[0] - 0.05 and r[2] <= slot_box[2] + 0.05
        # dấu chấm: thấp và hẹp; gạch dưới: rất thấp. Nét chữ mờ trên ảnh chụp có khi chỉ còn một mẩu thấp nhưng rộng,
        # không tính là dấu chấm. Bề rộng đổi sang cùng thước với chiều cao theo tỉ lệ ảnh
        ratio = image.width / image.height
        dot = (r[3] - r[1] <= 0.35 * tall and (r[2] - r[0]) * ratio <= 0.35 * tall) or r[3] - r[1] <= 0.12 * tall
        if inside and (not dots_only or dot):
            out.append([round(r[0] - 0.05, 2), round(r[1] - 0.05, 2), round(r[2] + 0.05, 2), round(r[3] + 0.05, 2)])
    return out


def extend_dots(image: Image.Image, box: list[float], row_box: list[float]) -> list[float]:
    """Hàng dấu chấm cuối dòng hay mờ, OCR dừng khung dòng sớm. Đi tiếp sang phải từ mép phải ô, còn gặp cụm mực thấp
    (dấu chấm) cách nhau không quá 1,5% trang thì nới ô tới đó."""
    tall = row_box[3] - row_box[1]
    right = box[2]
    for r in ink_runs(image, [box[2], row_box[1] - 0.2, min(100.0, box[2] + 30), row_box[3] + 0.2]):
        if r[0] - right > 1.5 or r[3] - r[1] > 0.35 * tall:
            break
        right = r[2]
    return [box[0], box[1], round(right + 0.05, 2), box[3]]


def widen_left(image: Image.Image, box: list[float]) -> list[float]:
    """Ô số trên bản scan đã có số viết tay: nét bút hay lấn ra trái khung model. Đi từ mép trái khung sang trái, còn gặp
    mực thì nới, gặp một khoảng trắng rộng 1/8 chiều cao ô (chỗ cách sau "Số:") thì dừng."""
    import numpy as np
    w, h = image.size
    x0, y0, x1, y1 = (round(box[0] * w / 100), round(box[1] * h / 100), round(box[2] * w / 100), round(box[3] * h / 100))
    gray = np.asarray(image.convert("L").crop((max(0, x0 - (x1 - x0)), y0, x0, y1)))
    if gray.size == 0:
        return box
    ink = (gray < 150).sum(axis=0) > 0
    gap, blank, edge = max(2, (y1 - y0) // 8), 0, len(ink)
    for i in range(len(ink) - 1, -1, -1):
        if ink[i]:
            blank, edge = 0, i
        else:
            blank += 1
            if blank >= gap:
                break
    return [round((x0 - (len(ink) - edge)) * 100 / w, 2), *box[1:]]


def ink_words(image: Image.Image, box, count: int) -> list[list[float]] | None:
    """Khung từng từ của một dòng chữ trên ảnh. Cột có mực liền nhau là một mẩu; count - 1 khoảng trắng rộng nhất là chỗ
    cách giữa các từ, khi chúng rộng hơn hẳn mọi khoảng hở còn lại (khe giữa hai chữ cái). Không tách rõ được thì trả
    None, để nơi gọi ước theo tỉ lệ ký tự."""
    import numpy as np
    x0, y0, x1, y1 = (round(v) for v in box)
    gray = np.asarray(image.convert("L").crop((x0, y0, x1, y1)))
    if gray.size == 0 or count < 1:
        return None
    ink = (gray < 150).sum(axis=0) > 0
    runs, start = [], None
    for i, on in enumerate(ink):
        if on and start is None:
            start = i
        elif not on and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(ink)))
    if len(runs) < count:
        return None
    gaps = sorted(range(len(runs) - 1), key=lambda i: runs[i + 1][0] - runs[i][1], reverse=True)
    width = lambda i: runs[i + 1][0] - runs[i][1]
    cut = sorted(gaps[:count - 1])
    rest = gaps[count - 1:]
    if cut and (min(width(i) for i in cut) < 0.12 * (y1 - y0) or (rest and min(width(i) for i in cut) <= max(width(i) for i in rest))):
        return None
    out, first = [], 0
    for i in cut + [len(runs) - 1]:
        out.append([x0 + runs[first][0], y0, x0 + runs[i][1], y1])
        first = i + 1
    return out


def has_text_layer(page, minimum: int = 20) -> bool:
    """Trang PDF có lớp text đủ dùng để đọc hàng chữ. Mẫu biểu, trang phụ lục không có Quốc hiệu nên không đòi chữ "CỘNG"
    như pdf_text.has_good_text; bản scan không có lớp text hay chỉ có vài ký tự rác."""
    return page.get_textpage().count_chars() >= minimum


# ---- phông của chữ in trên PDF

def char_fonts(page, width: int, height: int) -> list[dict]:
    """Phông, cỡ, màu của từng ký tự trên trang PDF (pypdfium2), khung theo phần trăm trang."""
    import pypdfium2.raw as raw
    textpage = page.get_textpage()
    page_w, page_h = page.get_size()
    out = []
    name = ctypes.create_string_buffer(128)
    flags = ctypes.c_int()
    r, g, b, a = (ctypes.c_uint() for _ in range(4))
    for i in range(textpage.count_chars()):
        char = textpage.get_text_range(i, 1)
        if not char.strip():
            continue
        left, bottom, right, top = textpage.get_charbox(i)
        size = raw.FPDFText_GetFontSize(textpage.raw, i)
        raw.FPDFText_GetFontInfo(textpage.raw, i, name, 128, ctypes.byref(flags))
        family = name.value.decode("latin-1", "replace")
        color = None
        if raw.FPDFText_GetFillColor(textpage.raw, i, ctypes.byref(r), ctypes.byref(g), ctypes.byref(b), ctypes.byref(a)):
            color = "#%02x%02x%02x" % (r.value, g.value, b.value)
        weight = raw.FPDFText_GetFontWeight(textpage.raw, i)
        ox, oy = ctypes.c_double(), ctypes.c_double()
        raw.FPDFText_GetCharOrigin(textpage.raw, i, ctypes.byref(ox), ctypes.byref(oy))
        out.append({"box": [left * 100 / page_w, (page_h - top) * 100 / page_h, right * 100 / page_w,
                            (page_h - bottom) * 100 / page_h],
                    "family": family, "size": round(float(size), 1), "color": color,
                    "origin": (page_h - oy.value) * 100 / page_h,  # đường chân chữ của ký tự
                    # cờ 64 của mô tả phông PDF là chữ nghiêng; tên phông thường ghi thêm Italic
                    "italic": bool(flags.value & 64) or bool(re.search(r"italic|oblique", family, re.I)),
                    "bold": weight >= 600 or bool(re.search(r"bold", family, re.I))})
    return out


def family_name(raw_name: str) -> str:
    """Tên phông đọc gọn: "ABCDEF+TimesNewRomanPS-ItalicMT" thành "Times New Roman"."""
    base = raw_name.split("+")[-1]
    base = re.sub(r"[-,](Bold|Italic|Oblique|Regular|BoldItalic|BoldOblique|MT|PSMT|PS).*$", "", base)
    base = re.sub(r"(PSMT|PS|MT)$", "", base)
    if re.search(r"times", base, re.I):
        return "Times New Roman"
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base).strip() or "Times New Roman"


def row_baseline(fonts: list[dict], box: list[float]) -> float | None:
    """Đường chân chữ của một hàng: trung vị gốc các ký tự trong hàng, đọc từ PDF."""
    inside = sorted(f["origin"] for f in fonts if box[0] - 0.2 <= (f["box"][0] + f["box"][2]) / 2 <= box[2] + 0.2
                    and box[1] - 0.2 <= (f["box"][1] + f["box"][3]) / 2 <= box[3] + 0.2)
    return round(inside[len(inside) // 2], 2) if inside else None


def row_font(fonts: list[dict], box: list[float]) -> dict | None:
    """Phông chiếm nhiều ký tự nhất trong một khung."""
    inside = [f for f in fonts if box[0] - 0.2 <= (f["box"][0] + f["box"][2]) / 2 <= box[2] + 0.2
              and box[1] - 0.2 <= (f["box"][1] + f["box"][3]) / 2 <= box[3] + 0.2]
    if not inside:
        return None
    counts: dict[tuple, int] = {}
    for f in inside:
        key = (family_name(f["family"]), f["size"], f["italic"], f["bold"], f["color"])
        counts[key] = counts.get(key, 0) + 1
    family, size, italic, bold, color = max(counts, key=counts.get)
    return {"family": family, "size": size, "italic": italic, "bold": bold, "color": color}


# ---- ô, hàng chứa ô

def pick_slots(zones: list[dict], first_page: int = 1) -> dict[str, dict | None]:
    """Ô số, ô ngày model tìm trên trang đầu, mỗi loại lấy ô có confidence cao nhất; dòng ngày ở cuối mẫu biểu vẫn tính."""
    out: dict[str, dict | None] = {}
    for kind in KINDS:
        found = [z for z in zones if z["kind"] == kind and z["page"] == first_page and not z.get("slot")]
        out[kind] = max(found, key=lambda z: z.get("confidence") or 0) if found else None
    return out


def row_at(rows: list[Row], box: list[float]) -> Row | None:
    """Hàng chứa ô: tâm dọc của hàng nằm trong ô (nới 0,6% trang) và hàng chồng ô theo chiều ngang."""
    cy = (box[1] + box[3]) / 2
    best = None
    for row in rows:
        rcy = (row.box[1] + row.box[3]) / 2
        if abs(rcy - cy) > max(0.6, (box[3] - box[1]) / 2 + 0.6):
            continue
        if row.box[2] < box[0] - 2 or row.box[0] > box[2] + 2:
            continue
        if best is None or abs(rcy - cy) < abs((best.box[1] + best.box[3]) / 2 - cy):
            best = row
    return best


NUMBER_ROW = re.compile(r"^\s*s[ốô]\s*[:.;]", re.I)
DATE_ROW = re.compile(r"ng[aàáảãạ]y.{0,20}th[aàáảãạ]ng.{0,20}n[aăâ]m", re.I)


def join_right(row: Row, rows: list[Row]) -> Row:
    """Dòng số có khoảng trống rộng trước "/" (chỗ để ghi số) thì bị gom thành hai hàng; ghép hàng bên phải bắt đầu bằng
    "/" và cùng dòng vào hàng "Số:"."""
    if "/" in row.text:
        return row
    cy = (row.box[1] + row.box[3]) / 2
    for other in rows:
        if other is row or not other.text.lstrip().startswith("/"):
            continue
        if abs((other.box[1] + other.box[3]) / 2 - cy) < 0.6 and 0 <= other.box[0] - row.box[2] < 20:
            box = [row.box[0], min(row.box[1], other.box[1]), other.box[2], max(row.box[3], other.box[3])]
            return Row(f"{row.text} {other.text.strip()}", box, row.words + other.words, row.font or other.font,
                       row.baseline if row.baseline is not None else other.baseline)
    return row


def find_row(kind: str, rows: list[Row]) -> Row | None:
    """Model không trả ô thì tìm dòng số ("Số:" đầu hàng) hay dòng ngày ("ngày … tháng … năm") trong các hàng chữ đã đọc,
    ưu tiên phần đầu trang (35% phía trên), như sơ đồ thể thức của Nghị định 30."""
    pattern = NUMBER_ROW if kind == "NUMBER" else DATE_ROW
    hits = [r for r in rows if pattern.search(r.text)]
    top = [r for r in hits if r.box[1] < 35]
    return (top or hits or [None])[0]


def char_x(word: Word, index: float) -> float:
    """Toạ độ x của mép trái ký tự thứ index trong một từ (index bằng số ký tự là mép phải từ). Lớp text cho khoảng x
    thật của từng ký tự; OCR thì chia đều bề rộng từ theo số ký tự."""
    if word.xs:
        i = int(index)
        return word.xs[i][0] if i < len(word.xs) else word.xs[-1][1]
    return word.box[0] + (word.box[2] - word.box[0]) * index / max(len(word.text), 1)


def char_line(row: Row) -> tuple[str, list[tuple[float, float]]]:
    """Chữ của hàng kèm khoảng x của từng ký tự. Hàng có từng từ (lớp text, OCR tách được từ) thì chia trong từng từ;
    không có thì chia đều cả hàng. Dấu cách giữa hai từ chiếm khoảng hở giữa chúng."""
    words = row.words or [Word(row.text, row.box)]
    text, spans = "", []
    for k, w in enumerate(words):
        if k:
            text += " "
            spans.append((words[k - 1].box[2], w.box[0]))
        for i, ch in enumerate(w.text):
            text += ch
            spans.append((char_x(w, i), char_x(w, i + 1)))
    return text, spans


def is_blank(text: str) -> bool:
    """Chỗ còn trống: chỉ có dấu chấm, dấu "…", gạch dưới, khoảng trắng."""
    return bool(BLANK.fullmatch(text or ""))


def slot(box: list[float], row: Row, current: str, filled: bool, align: str, prefix: str = "", grow: bool = False) -> dict:
    """Một chỗ ghi: khung theo phần trăm trang (cao bằng hàng chữ), chữ đang có, đã có hay còn trống, cách canh chữ ghi
    vào, và chữ in sẵn đứng ngay trước chỗ trống (phần "BC-" của ký hiệu, "20" của năm) mà người dùng không gõ lại. grow:
    chỗ trống ở đầu hay cuối hàng (địa danh, ký hiệu, năm), chữ dài hơn hàng dấu chấm thì được tràn ra phần giấy trắng
    bên ngoài thay vì thu nhỏ."""
    return {"box": [round(box[0], 2), round(row.box[1] - 0.15, 2), round(box[2], 2), round(row.box[3] + 0.15, 2)],
            "baseline": row.baseline, "current": current.strip(), "filled": filled, "align": align,
            "prefix": re.sub(r"\s*([-/])\s*", r"\1", prefix), "grow": grow}


def number_slots(row: Row) -> dict[str, dict]:
    """Dòng "Số: …/BC-……": ô số từ sau dấu hai chấm tới trước dấu "/" đầu tiên, canh phải sát "/". Ký hiệu in còn dở
    (có dấu chấm) thì thêm ô ký hiệu từ dấu chấm đầu tiên tới hết hàng; phần đã in trước đó ("BC-") giữ nguyên."""
    text, spans = char_line(row)
    m = re.match(r"\s*s[ốô]\s*[:.;]?\s*", text, re.I)
    if not m or not m.group().strip():
        return {}
    head = len(m.group().rstrip())
    left = spans[head - 1][1] + 0.05
    slash = text.find("/", head)
    out = {}
    if slash < 0:
        current = text[head:]
        # chưa có "/": chữ canh trái; khi ghi, chữ lùi một dấu cách sau dấu hai chấm (layout)
        out["NUMBER"] = slot([left, 0, row.box[2], 0], row, current, not is_blank(current), "left", grow=True)
        return out
    current = text[head:slash]
    # canh phải sát dấu "/": "Số: 05/QĐ-UBND"
    out["NUMBER"] = slot([left, 0, spans[slash][0] - 0.02, 0], row, current, not is_blank(current), "right")
    rest = text[slash + 1:]
    dots = re.search(r"[.…_]", rest)
    if dots or not rest.strip():
        start = slash + 1 + (dots.start() if dots else 0)
        x0 = spans[start][0] if start < len(spans) else spans[slash][1] + 0.1
        out["SYMBOL"] = slot([x0, 0, max(row.box[2], x0 + 1), 0], row, rest[start - slash - 1:], False, "left",
                             prefix=text[slash + 1:start].strip(), grow=True)
    return out


# chữ "ngày", "tháng", "năm" in sẵn; OCR bản scan hay đọc sai dấu ("nam", "thang"), nên không đòi đúng dấu
DAY_WORD, MONTH_WORD, YEAR_WORD = r"ng[aàáảãạ]y", r"th[aàáảãạ]ng", r"n[aăâ]m"


def date_slots(row: Row) -> dict[str, dict]:
    """Dòng "<địa danh>, ngày … tháng … năm …": mỗi chỗ trống một ô, chữ "ngày", "tháng", "năm" in sẵn giữ nguyên. Năm in
    dở ("20…") thì ô năm chỉ phủ phần dấu chấm, giữ "20" đã in."""
    text, spans = char_line(row)
    day = re.search(DAY_WORD, text, re.I)
    if not day:
        return {}
    out = {}
    comma = text.rfind(",", 0, day.start())
    end = comma if comma >= 0 else day.start()
    place = text[:end].strip()
    if end > 0:
        x1 = spans[end][0] - 0.05 if comma >= 0 else spans[day.start()][0] - 0.6
        # địa danh phải có ít nhất hai chữ cái; OCR hay đọc hàng dấu chấm thành "1...."
        named = sum(c.isalpha() for c in place) >= 2
        out["PLACE"] = slot([spans[0][0], 0, x1, 0], row, place, named, "right", grow=True)
        out["PLACE"]["comma"] = comma < 0  # dòng in thiếu dấu phẩy sau địa danh: ghi kèm dấu phẩy (Nghị định 30)
    month = re.search(MONTH_WORD, text[day.end():], re.I)
    month_at = day.end() + month.start() if month else None
    year = re.search(YEAR_WORD, text[month_at or day.end():], re.I)
    year_at = (month_at or day.end()) + year.start() if year else None
    # ô ngày, ô tháng là trọn khoảng giữa hai chữ in, chữ ghi canh giữa nên tự có khoảng cách hai bên
    gap = 0.05
    if month_at is not None:
        current = text[day.end():month_at]
        out["DAY"] = slot([spans[day.end() - 1][1] + gap, 0, spans[month_at][0] - gap, 0], row, current, not is_blank(current), "center")
        if year_at is not None:
            current = text[month_at + 5:year_at]
            out["MONTH"] = slot([spans[month_at + 4][1] + gap, 0, spans[year_at][0] - gap, 0], row, current,
                                not is_blank(current), "center")
    if year_at is not None:
        tail = text[year_at + 3:]
        printed = re.match(r"\s*(\d*)", tail)
        digits = printed[1]
        start = year_at + 3 + printed.end()
        if len(digits) == 4:
            # năm đã in đủ: ô phủ bốn chữ số, để bấm Đổi thì ghi đè được
            x0 = spans[start - 4][0]
        else:
            x0 = spans[start - 1][1] + (0.02 if digits else SPACE) if start > 0 else row.box[0]
        rest = text[start:]
        out["YEAR"] = slot([x0, 0, max(row.box[2], x0 + 1), 0], row, digits + rest.strip(), len(digits) == 4, "left",
                           prefix=digits if len(digits) < 4 else "", grow=True)
    return out


# ---- chữ sẽ ghi

def pad_number(number: str) -> str:
    """Số dưới 10 thêm số 0 phía trước (Nghị định 30)."""
    number = (number or "").strip()
    return f"{int(number):02d}" if number.isdigit() and int(number) < 10 else number


def parse_date(values: dict) -> tuple[int | None, int | None, int | None]:
    """Ngày, tháng, năm người dùng chọn; /v1 có thể gửi issueDate dạng năm-tháng-ngày."""
    if values.get("issueDate"):
        try:
            d = date.fromisoformat(values["issueDate"])
            return d.day, d.month, d.year
        except ValueError:
            return None, None, None
    get = lambda k: int(values[k]) if str(values.get(k) or "").isdigit() else None
    return get("day"), get("month"), get("year")


def date_error(day: int | None, month: int | None, year: int | None) -> str | None:
    if day and month and year:
        try:
            date(year, month, day)
        except ValueError:
            return f"Tháng {month} năm {year} không có ngày {day}"
    return None


def slot_text(kind: str, item: dict, values: dict) -> str | None:
    """Chữ ghi vào một chỗ trống, đã thêm số 0 theo Nghị định 30: ngày dưới 10, tháng 1 và 2, số dưới 10."""
    day, month, year = parse_date(values)
    if kind == "NUMBER":
        return pad_number(values.get("issueNumber") or "") or None
    if kind == "SYMBOL":
        symbol = (values.get("symbol") or "").strip()
        symbol = re.sub(r"\s*([-/])\s*", r"\1", symbol)
        return symbol[len(item["prefix"]):] if item["prefix"] and symbol.startswith(item["prefix"]) else symbol or None
    if kind == "PLACE":
        place = (values.get("place") or "").strip()
        return (place + ("," if item.get("comma") else "")) or None if place else None
    if kind == "DAY":
        return f"{day:02d}" if day else None
    if kind == "MONTH":
        return (f"{month:02d}" if month < 3 else str(month)) if month else None
    if kind == "YEAR":
        if not year:
            return None
        text = str(year)
        return text[len(item["prefix"]):] if item["prefix"] and text.startswith(item["prefix"]) else text
    return None


def line_text(kind: str, values: dict) -> str | None:
    """Cả dòng, chỉ dùng khi văn bản không có dòng số hay dòng ngày."""
    if kind == "NUMBER":
        number = pad_number(values.get("issueNumber") or "")
        if not number:
            return None
        symbol = (values.get("symbol") or "").strip()
        return f"Số: {number}/{symbol}" if symbol else f"Số: {number}"
    day, month, year = parse_date(values)
    if not (day and month and year) or date_error(day, month, year):
        return None
    mm = f"{month:02d}" if month < 3 else str(month)
    text = f"ngày {day:02d} tháng {mm} năm {year}"
    place = (values.get("place") or "").strip()
    return f"{place}, {text}" if place else text


def default_font(kind: str) -> dict:
    return {"family": "Times New Roman", "size": NĐ30_SIZE, "italic": kind == "DATE", "bold": False, "color": "#000000",
            "source": "default"}


def font_for(kind: str, row: Row | None) -> dict:
    """Phông của chữ in trên hàng chứa ô; thiếu phần nào thì lấy phần đó theo Nghị định 30. Bản scan không có phông thì
    ước cỡ chữ theo chiều cao hàng (khung OCR ôm từ đỉnh chữ hoa tới chân chữ g, y, chừng 1,15 cỡ chữ)."""
    base = default_font(kind)
    if row and row.font:
        for key in ("family", "size", "italic", "bold", "color"):
            if row.font.get(key) is not None:
                base[key] = row.font[key]
        base["source"] = "pdf" if row.font.get("italic") is not None else "default"
    elif row and row.size_pt:
        base["size"] = row.size_pt
    return base


# ---- gợi ý thể thức (Nghị định 30/2020/NĐ-CP, Phụ lục I): chỉ những chỗ người dùng nên biết, không nhắc phông, cỡ chữ

def warn(text: str) -> dict:
    return {"level": "warn", "text": text}


def number_hints(row: Row | None, doc_type: str | None) -> list[dict]:
    if row is None:
        return []
    out = []
    text = row.text.strip()
    m = re.match(r"(s[ốô]|SỐ)\s*(:?)", text, re.I)
    if m:
        if m[1] != "Số":
            out.append(warn('Chữ "Số" viết chữ thường, chỉ hoa chữ S'))
        if not m[2]:
            out.append(warn('Thiếu dấu hai chấm sau "Số"'))
    if "/" not in text:
        out.append(warn('Thiếu dấu "/" giữa số và ký hiệu'))
        return out
    symbol = symbol_of(row)
    if not symbol or re.search(r"[.…_]", symbol):
        return out
    if sum(c.islower() for c in symbol) > sum(c.isupper() for c in symbol):
        # chữ viết tắt chuẩn có khi mang chữ thường ("TTg", "TTr", "CTr"), nên chỉ bắt khi chữ thường nhiều hơn chữ hoa
        out.append(warn("Ký hiệu viết chữ in hoa"))
    elif re.search(r"\s", symbol):
        out.append(warn("Các nhóm chữ trong ký hiệu nối bằng gạch nối, không cách chữ"))
    elif doc_type and doc_type in TYPE_ABBR:
        first = re.split(r"[-/]", symbol)[0]
        if first != TYPE_ABBR[doc_type]:
            out.append(warn(f'Ký hiệu "{first}" chưa khớp loại {doc_type} ({TYPE_ABBR[doc_type]})'))
    return out


def date_hints(row: Row | None, year: int | None) -> list[dict]:
    if row is None:
        return []
    out = []
    text = row.text.strip()
    if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", text):
        out.append(warn('Ngày viết đủ chữ: "ngày 05 tháng 8 năm 2026", không viết "5/8/2026"'))
    place = place_of(row)
    if re.search(r"ngày", text, re.I) and not is_blank(place):
        if place[0].islower():
            out.append(warn("Địa danh viết hoa chữ cái đầu"))
        if not re.search(r",\s*ngày", text, re.I):
            out.append(warn("Thiếu dấu phẩy sau địa danh"))
    printed = re.search(r"năm\s*(\d{4})\b", text, re.I)
    if printed and year and int(printed[1]) != year:
        out.append(warn(f"Năm in sẵn {printed[1]} khác năm ban hành {year}"))
    day = re.search(r"ngày\s*(\d+)\b", text, re.I)
    if day and len(day[1]) == 1:
        out.append(warn("Ngày dưới 10 thêm số 0 phía trước"))
    month = re.search(r"tháng\s*(\d+)\b", text, re.I)
    if month and month[1] in ("1", "2"):
        out.append(warn("Tháng 1, 2 thêm số 0 phía trước"))
    return out


def symbol_of(row: Row | None) -> str:
    """Ký hiệu in sẵn sau "/" đầu tiên của dòng số. Dòng ghép từ các mẩu chữ có khi chèn dấu cách quanh gạch nối
    ("QĐ -TĐC"), nên bỏ dấu cách quanh "-" và "/"."""
    if not row or "/" not in row.text:
        return ""
    return re.sub(r"\s*([-/])\s*", r"\1", row.text.split("/", 1)[1].strip())


def place_of(row: Row | None) -> str:
    """Địa danh in sẵn trước ", ngày" của dòng ngày."""
    if not row:
        return ""
    m = re.match(r"\s*(.*?)\s*,?\s*ngày", row.text, re.I)
    return m[1].strip(" ,") if m else ""


def overlap_hint(box: list[float], rows: list[Row]) -> dict | None:
    """Cả dòng đặt ở chỗ mặc định mà đè lên chữ khác của văn bản: nhắc kéo tới chỗ trống."""
    area = max((box[2] - box[0]) * (box[3] - box[1]), 1e-6)
    for row in rows:
        w = min(box[2], row.box[2]) - max(box[0], row.box[0])
        h = min(box[3], row.box[3]) - max(box[1], row.box[1])
        if w > 0 and h > 0 and w * h > 0.15 * area and not is_blank(row.text):
            snippet = row.text if len(row.text) <= 30 else row.text[:28] + "…"
            return warn(f'Đang đè lên chữ "{snippet}", kéo tới chỗ trống')
    return None


# ---- phân tích một trang

def model_slots(kind: str, zone: dict) -> dict[str, dict]:
    """Không đọc được hàng chữ (bản scan OCR hỏng) mà model có ô: dùng thẳng ô của model. Ô ngày của model phủ cả "… tháng
    …", nên chia đôi làm ô ngày và ô tháng, chữ "tháng" ở giữa."""
    x0, y0, x1, y1 = zone["box"]
    fake = Row("", [x0, y0 + 0.15, x1, y1 - 0.15], baseline=y1 - 0.25 * (y1 - y0))
    if kind == "NUMBER":
        return {"NUMBER": slot([x0, 0, x1, 0], fake, "", False, "right")}
    third = (x1 - x0) / 3
    return {"DAY": slot([x0, 0, x0 + third, 0], fake, "", False, "center"),
            "MONTH": slot([x1 - third, 0, x1, 0], fake, "", False, "center")}


# chỗ trống model khoanh riêng (issue #54), cách canh chữ ghi vào như date_slots
SLOT_ALIGN = {"DAY": "center", "MONTH": "center", "YEAR": "left", "PLACE": "right"}


def slot_zone(zones: list[dict], key: str, first_page: int, near: list[float] | None) -> dict | None:
    """Ô chỗ trống loại key (DAY, MONTH, YEAR, PLACE) model khoanh trên trang đầu, cùng hàng với near (tâm dọc lệch không
    quá nửa chiều cao hàng cộng 0,6% trang); near là None thì lấy ô điểm cao nhất."""
    found = [z for z in zones if z.get("slot") and z["kind"] == key and z["page"] == first_page]
    if near is not None:
        cy = (near[1] + near[3]) / 2
        found = [z for z in found if abs((z["box"][1] + z["box"][3]) / 2 - cy) <= (near[3] - near[1]) / 2 + 0.6]
    return max(found, key=lambda z: z.get("confidence") or 0) if found else None


def model_date_slots(slots: dict, zones: list[dict], first_page: int, near: list[float] | None) -> dict:
    """Bản scan, ảnh: OCR không cho toạ độ từng chữ nên ô ước theo tỉ lệ ký tự hay lệch; model có ô ngày, tháng, năm, địa
    danh thì lấy khoảng ngang theo ô của model, chữ đang có và cờ đã điền vẫn theo OCR. Ô OCR không tìm ra thì dựng từ ô
    model. Ô năm OCR đã tìm ra thì giữ nguyên: khung năm của model hay trùm cả chữ in "năm 20", lấy theo nó thì số năm đè
    lên chữ in (golden 24/12/2026, bản scan và ảnh: 15/47 ô năm đúng chỗ)."""
    for key, align in SLOT_ALIGN.items():
        z = slot_zone(zones, key, first_page, near)
        s = slots.get(key)
        if not z or (key == "YEAR" and s is not None):
            continue
        x0, y0, x1, y1 = z["box"]
        if s is None:
            fake = Row("", [x0, y0 + 0.15, x1, y1 - 0.15], baseline=y1 - 0.25 * (y1 - y0))
            slots[key] = slot([x0, 0, x1, 0], fake, "", False, align, grow=key in ("YEAR", "PLACE"))
            slots[key]["model"] = True
            if key == "PLACE":
                slots[key]["comma"] = False
            continue
        s["box"][0], s["box"][2] = round(x0, 2), round(x1, 2)
        s["model"] = True
    return slots


def collides(box: list[float], rows: list[Row], image: Image.Image | None) -> bool:
    """Khung có chạm chữ hay nét kẻ của văn bản không: có ảnh trang thì xem có mực trong khung (nới 0,3% trên dưới), không
    thì xem có hàng chữ nào chồng lên khung hay cách khung chưa tới 0,3% theo chiều dọc."""
    if image is not None:
        # dấu tiếng Việt nhô cao hơn khung chữ, nên phía trên nới rộng hơn phía dưới
        return bool(ink_runs(image, [box[0], box[1] - 0.6, box[2], box[3] + 0.3]))
    for row in rows:
        if min(box[2], row.box[2]) > max(box[0], row.box[0]) and min(box[3] + 0.3, row.box[3]) > max(box[1] - 0.3, row.box[1]):
            return True
    return False


def blank_spot(box: list[float], rows: list[Row], image: Image.Image | None = None, limit: float = 8.0) -> list[float]:
    """Cả dòng đặt ở chỗ mặc định mà đè lên chữ của văn bản: dời lên xuống từng 0,2% trang, tới chỗ giấy trắng gần nhất
    trong khoảng limit; không có chỗ nào trắng thì để nguyên chỗ mặc định (gợi ý nhắc kéo đi)."""
    for k in range(int(limit / 0.2) + 1):
        for sign in (1, -1) if k else (1,):
            dy = sign * k * 0.2
            moved = [box[0], box[1] + dy, box[2], box[3] + dy]
            if not collides(moved, rows, image):
                return [round(v, 2) for v in moved]
    return box


def analyze(zones: list[dict], rows: list[Row], first_page: int = 1, values: dict | None = None,
            image: Image.Image | None = None) -> dict:
    """Chỗ ghi số, ngày trên trang đầu. rows: hàng chữ của trang đó. values: số, ký hiệu, địa danh, ngày, tháng, năm (hay
    issueDate), docType, boxes (ô người dùng đã kéo, theo tên ô), edit (các ô đã có chữ mà người dùng bấm Đổi). image: ảnh
    trang (bản scan, ảnh chụp), để chỉ xoá đúng vết mực trong ô khi hàng chữ đọc bằng OCR."""
    values = values or {}
    spots = defaults()
    zone_of = pick_slots(zones, first_page)
    edit = set(values.get("edit") or [])
    moved = values.get("boxes") or {}
    day, month, year = parse_date(values)
    out: dict = {"writes": [], "errors": []}
    if date_error(day, month, year):
        out["errors"].append(date_error(day, month, year))
    for kind in KINDS:
        zone = zone_of[kind]
        row = row_at(rows, zone["box"]) if zone else find_row(kind, rows)
        if row and kind == "NUMBER":
            row = join_right(row, rows)
        slots = (number_slots(row) if kind == "NUMBER" else date_slots(row)) if row else {}
        source = "model" if zone else "text"
        if zone and row and "NUMBER" in slots and not any(w.xs for w in row.words):
            # hàng đọc bằng OCR không có toạ độ từng ký tự, chỉ ước theo tỉ lệ; ô số thì dùng khung model (gắn nhãn đúng
            # chỗ trống trước "/"), ước sai là phủ mất dấu "/"
            # mép trái không vượt quá xa dấu hai chấm sau "Số" (ước theo tỉ lệ ký tự, lệch được nửa phần trăm), kể cả
            # khi nơi gọi đã nới khung theo vết mực của số viết tay (widen_left)
            colon = slots["NUMBER"]["box"][0]
            if slots["NUMBER"]["filled"]:
                slots["NUMBER"]["box"][0] = max(zone["box"][0], colon - 0.5)
            else:
                # chỗ còn trống: hàng dấu chấm bắt đầu ngay sau dấu hai chấm, có khi trước khung model; lấy từ dấu hai
                # chấm để xoá hết dấu chấm (chỉ xoá cụm mực thấp nên dấu hai chấm cao hơn vẫn còn)
                slots["NUMBER"]["box"][0] = min(zone["box"][0], colon + 0.2)
            if "/" in row.text:
                slots["NUMBER"]["box"][2] = zone["box"][2]
        scan_row = row is None or not any(w.xs for w in row.words)
        near = row.box if row else zone["box"] if zone else None
        if kind == "DATE" and scan_row and slot_zone(zones, "DAY", first_page, near):
            # model khoanh từng chỗ trống (issue #54): dùng ô của model thay cho chia ô theo tỉ lệ
            slots = model_date_slots(slots, zones, first_page, near)
            if source == "text":
                source = "model"
        elif not slots and zone:
            slots = model_slots(kind, zone)
        elif zone and kind == "DATE" and not ("DAY" in slots and "MONTH" in slots):
            # OCR đọc hỏng chữ "tháng", "năm" (bản scan mờ): ô ngày, ô tháng lấy theo khung model
            for key, value in model_slots(kind, zone).items():
                slots.setdefault(key, value)
        line = not slots
        if line:
            source = "default"
            box = moved.get(f"{kind}_LINE") or blank_spot(spots["line"][kind], rows, image)
            fake = Row("", [box[0], box[1] + 0.15, box[2], box[3] - 0.15], baseline=box[3] - 0.15 - 0.22 * (box[3] - box[1]))
            slots = {f"{kind}_LINE": slot(box, fake, "", False, "center")}
        font = font_for(kind, row)
        item = {"source": source, "confidence": round(zone["confidence"], 3) if zone and zone.get("confidence") else None,
                "line": line, "row": row.text if row else None, "font": font, "slots": slots,
                "hints": number_hints(row, values.get("docType")) if kind == "NUMBER" else date_hints(row, year)}
        if kind == "NUMBER":
            item["symbol"] = symbol_of(row)
        else:
            item["place"] = place_of(row) if row else ""
        if line:
            hit = overlap_hint(slots[f"{kind}_LINE"]["box"], rows)
            if hit:
                item["hints"].append(hit)
        for key, s in slots.items():
            if s["baseline"] is None:
                s["baseline"] = round(s["box"][3] - 0.15 - 0.22 * (s["box"][3] - s["box"][1] - 0.3), 2)
            if moved.get(key) and not line:
                # ô kéo đi thì đường chân chữ đi theo, giữ khoảng cách tới mép trên như lúc đầu
                s["baseline"] = round(moved[key][1] + s["baseline"] - s["box"][1], 2)
                s["box"] = moved[key]
            if s["baseline"] is None:
                s["baseline"] = round(s["box"][3] - 0.15 - 0.22 * (s["box"][3] - s["box"][1] - 0.3), 2)
            if moved.get(key) and not line:
                hit = overlap_hint(s["box"], [r for r in rows if r is not row])
                if hit:
                    item["hints"].append(hit)
            # chỗ còn trống trên ảnh: chỉ xoá dấu chấm; chỗ đã có chữ mà bấm Đổi thì phủ trắng cả ô (ô số lấy theo khung
            # model, đã nới theo vết mực số viết tay)
            if image is not None and not line and not s["filled"] and (row is None and s.get("model") or row is not None
                                                                       and not any(w.xs for w in row.words)):
                band = row.box if row is not None else s["box"]
                if s["grow"] and s["align"] == "left":
                    s["box"] = extend_dots(image, s["box"], band)
                s["erase"] = erase_boxes(image, s["box"], band, dots_only=True)
                if s["erase"]:
                    # ô ước theo tỉ lệ ký tự hay lệch, còn hàng dấu chấm thì thấy rõ trên ảnh: canh chữ theo hàng dấu chấm
                    if s["align"] in ("left", "center"):
                        s["box"][0] = min(e[0] for e in s["erase"])
                    if s["align"] in ("right", "center"):
                        s["box"][2] = max(e[2] for e in s["erase"])
            if line:
                s["text"] = line_text(kind, values)
            elif kind == "DATE" and (out["errors"] or not (day and month and year)):
                # ngày ghi một lần cho trọn: thiếu ngày, tháng hay năm thì chưa ghi ô nào của dòng ngày
                s["text"] = None
            else:
                s["text"] = slot_text(key, s, values)
            # ô đã có chữ thì chỉ ghi khi người dùng bấm Đổi
            if s["text"] and (not s["filled"] or key in edit):
                out["writes"].append({"key": key, "text": s["text"], "box": s["box"], "baseline": s["baseline"],
                                      "font": font, "align": s["align"], "grow": s["grow"] or line, "erase": s.get("erase")})
        out[kind.lower()] = item
    # văn bản thiếu cả hai dòng: dòng số và dòng ngày nằm cùng một hàng như Nghị định 30, lấy hàng thấp hơn trong hai chỗ
    # trắng đã tìm (phần đầu văn bản ở trên, xuống thấp hơn thì ít đụng chữ)
    number, date_item = out["number"], out["date"]
    if number["line"] and date_item["line"] and not moved.get("NUMBER_LINE") and not moved.get("DATE_LINE"):
        a, b = number["slots"]["NUMBER_LINE"], date_item["slots"]["DATE_LINE"]
        low = a if a["box"][1] >= b["box"][1] else b
        for other in (a, b):
            if other is not low:
                dy = low["box"][1] - other["box"][1]
                other["box"] = [other["box"][0], low["box"][1], other["box"][2], low["box"][3]]
                other["baseline"] = round(other["baseline"] + dy, 2)
        for w in out["writes"]:
            if w["key"] in ("NUMBER_LINE", "DATE_LINE"):
                src = a if w["key"] == "NUMBER_LINE" else b
                w["box"], w["baseline"] = src["box"], src["baseline"]
    out["rows"] = [{"text": r.text, "box": r.box} for r in rows]
    return out


# ---- ghi lên tệp

FONT_FILES = {(False, False): "Tinos-Regular.ttf", (True, False): "Tinos-Italic.ttf", (False, True): "Tinos-Bold.ttf",
              (True, True): "Tinos-BoldItalic.ttf"}


def font_file(font: dict) -> Path:
    """Phông nhúng trong PDF thường chỉ có các chữ văn bản đã dùng, nên ghi bằng Tinos (đo chữ như Times New Roman, đủ
    chữ Việt, giấy phép OFL, đóng gói trong trat/fonts) theo kiểu nghiêng, đậm của chữ in."""
    return FONTS / FONT_FILES[(bool(font.get("italic")), bool(font.get("bold")))]


class FillError(ValueError):
    """Chữ không vừa ô dù đã thu nhỏ tới MIN_SIZE: người dùng kéo rộng ô."""


@dataclass
class Write:
    key: str
    text: str
    box: list[float]  # phần trăm trang
    baseline: float  # đường chân chữ, phần trăm chiều cao trang
    font: dict
    align: str  # left, right, center
    grow: bool = False  # chữ được tràn ra ngoài ô thay vì thu nhỏ
    erase: list[list[float]] | None = None  # chỉ xoá các vết mực này (hàng đọc bằng OCR) thay vì phủ trắng cả ô


def writes_of(found: dict) -> list[Write]:
    return [Write(w["key"], w["text"], w["box"], w["baseline"], w["font"], w["align"], w.get("grow", False), w.get("erase"))
            for w in found["writes"]]


def layout(w: Write, x0: float, x1: float, size: float, path: Path, smallest: float) -> tuple[float, float, float, float]:
    """Cỡ chữ, x bắt đầu chữ và khoảng x của ô trắng. Ô thường thì thu nhỏ chữ cho vừa; ô được tràn thì giữ cỡ, ô trắng
    nới theo chữ để phủ hết dấu chấm nằm dưới chữ."""
    per = ImageFont.truetype(str(path), 100).getlength(w.text) / 100  # bề rộng chữ ở cỡ 1
    if w.align == "center":
        # ô ngày, ô tháng nằm giữa hai chữ in: chừa mỗi bên chừng nửa dấu cách (0,15 cỡ chữ); chật quá thì thu chữ, nhỏ
        # nhất 0,9 cỡ chữ của hàng để không lệch hẳn với chữ in bên cạnh
        room = (x1 - x0) - 0.3 * size
        if per * size > room:
            size = max(0.9 * size, room / per)
    elif w.align == "right" and not w.grow:
        # ô số canh phải sát dấu "/": chừa bên trái một dấu cách sau "Số:"; chật thì thu chữ, nhỏ nhất 0,9 cỡ chữ
        room = (x1 - x0) - 0.25 * size
        if per * size > room:
            size = max(0.9 * size, room / per)
    elif not w.grow:
        size = fit_size(w.text, path, size, x1 - x0, smallest)
    length = per * size
    x = place_x(w, x0, x1, length)
    if w.key == "NUMBER" and w.align == "left":
        # số ghi ngay sau "Số:" khi dòng chưa có "/": cách dấu hai chấm một dấu cách
        x += 0.25 * size
    return size, x, min(x0, x), max(x1, x + length)


def fit_size(text: str, font_path: Path, size: float, width: float, smallest: float) -> float:
    """Cỡ chữ để chữ vừa bề rộng ô (cùng đơn vị với width); phải nhỏ hơn smallest mới vừa thì báo kéo rộng ô."""
    per = ImageFont.truetype(str(font_path), 100).getlength(text) / 100  # bề rộng chữ ở cỡ 1
    if per * size <= width:
        return size
    if width / per < smallest:
        raise FillError(f'"{text}" dài quá ô, kéo rộng ô')
    return width / per


def place_x(write: Write, x0: float, x1: float, length: float) -> float:
    return x0 if write.align == "left" else (x1 - length if write.align == "right" else (x0 + x1 - length) / 2)


def color_rgb(color: str | None) -> tuple[int, int, int]:
    if color and re.fullmatch(r"#[0-9a-fA-F]{6}", color):
        return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5))
    return (0, 0, 0)


def write_image(image: Image.Image, writes: list[Write]) -> Image.Image:
    """Ghi lên ảnh trang: ô trắng phủ dấu chấm, chữ mới đặt trên đường chân chữ của hàng; cỡ theo pt quy ra pixel, coi
    trang rộng 210 mm như khổ A4."""
    out = image.convert("RGB").copy()
    draw = ImageDraw.Draw(out)
    dpi = out.width / (210 / 25.4) if out.width < out.height else out.width / (297 / 25.4)
    for w in writes:
        x0, y0, x1, y1 = w.box[0] * out.width / 100, w.box[1] * out.height / 100, w.box[2] * out.width / 100, w.box[3] * out.height / 100
        path = font_file(w.font)
        size_px, x, r0, r1 = layout(w, x0, x1, w.font["size"] * dpi / 72, path, MIN_SIZE * dpi / 72)
        font = ImageFont.truetype(str(path), round(size_px))
        if w.erase is not None:
            for e in w.erase:
                draw.rectangle([e[0] * out.width / 100, e[1] * out.height / 100, e[2] * out.width / 100, e[3] * out.height / 100],
                               fill=(255, 255, 255))
        else:
            draw.rectangle([r0, y0, r1, y1], fill=(255, 255, 255))
        draw.text((x, w.baseline * out.height / 100), w.text, font=font, fill=color_rgb(w.font.get("color")), anchor="ls")
    return out


def is_signed(pdf) -> bool:
    import pypdfium2.raw as raw
    return raw.FPDF_GetSignatureCount(pdf.raw) > 0


def write_pdf(source: Path, target: Path, page_index: int, writes: list[Write]) -> bool:
    """Ghi lên một trang PDF: hình chữ nhật trắng phủ dấu chấm rồi đối tượng chữ bằng phông Tinos nhúng kèm, gốc chữ đặt
    trên đường chân chữ của hàng. PDF đã ký số thì lưu kiểu ghi nối vào cuối tệp (incremental update), để chữ ký cũ vẫn
    kiểm tra được trên bản đã ký trước đó; trình đọc PDF sẽ báo tệp có thay đổi sau khi ký. Trả True khi tệp đã ký số."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    pdf = pdfium.PdfDocument(str(source))
    signed = is_signed(pdf)
    page = pdf[page_index]
    width, height = page.get_size()
    loaded: dict[Path, object] = {}
    keep = []  # giữ bộ đệm phông sống tới lúc lưu
    for w in writes:
        x0, x1 = w.box[0] * width / 100, w.box[2] * width / 100
        top, bottom = height - w.box[1] * height / 100, height - w.box[3] * height / 100
        path = font_file(w.font)
        size, x, r0, r1 = layout(w, x0, x1, float(w.font["size"]), path, MIN_SIZE)
        covers = [[r0, bottom, r1, top]] if w.erase is None else [
            [e[0] * width / 100, height - e[3] * height / 100, e[2] * width / 100, height - e[1] * height / 100] for e in w.erase]
        for a, b, c, d in covers:
            rect = raw.FPDFPageObj_CreateNewRect(a, b, c - a, d - b)
            raw.FPDFPageObj_SetFillColor(rect, 255, 255, 255, 255)
            raw.FPDFPath_SetDrawMode(rect, raw.FPDF_FILLMODE_ALTERNATE, False)
            raw.FPDFPage_InsertObject(page.raw, rect)
        if path not in loaded:
            data = path.read_bytes()
            buffer = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
            keep.append(buffer)
            loaded[path] = raw.FPDFText_LoadFont(pdf.raw, buffer, len(data), raw.FPDF_FONT_TRUETYPE, True)
        obj = raw.FPDFPageObj_CreateTextObj(pdf.raw, loaded[path], size)
        encoded = (w.text + "\x00").encode("utf-16-le")
        raw.FPDFText_SetText(obj, ctypes.cast(ctypes.c_char_p(encoded), ctypes.POINTER(raw.FPDF_WCHAR)))
        red, green, blue = color_rgb(w.font.get("color"))
        raw.FPDFPageObj_SetFillColor(obj, red, green, blue, 255)
        raw.FPDFPageObj_Transform(obj, 1, 0, 0, 1, x, height - w.baseline * height / 100)
        raw.FPDFPage_InsertObject(page.raw, obj)
    raw.FPDFPage_GenerateContent(page.raw)
    pdf.save(str(target), flags=raw.FPDF_INCREMENTAL if signed else 0)
    page.close()
    pdf.close()
    return signed
