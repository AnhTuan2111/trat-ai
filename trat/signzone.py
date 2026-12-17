"""Nhãn vùng ký số, con dấu, dòng số, dòng ngày cho trat-sign-layout v2 (issue #29), và luật đặt vùng ký của hệ thống
quản lý văn bản để làm mốc so.

Toạ độ mọi khung là pixel của ảnh trang vẽ ở pdf_text.DPI, gốc trên trái, dạng [x0, y0, x1, y1].
"""
import re
import unicodedata

import numpy as np
import pypdfium2.raw as raw

from trat import pdf_text
from trat.docmodel import fold

# seam: dấu giáp lai, nửa con dấu ở mép trang; mark: dấu mức độ khẩn, mật ("HỎA TỐC", "KHẨN"). Hai loại này để model
# nhận ra mọi vết mực đỏ trên bản đã ký thay vì coi chúng là con dấu hay chữ ký; hệ thống chưa nhận hai loại này nên
# trat.signlayout không trả ra (issue #49). Model train trước v5 chỉ có sáu loại đầu (LABELS_V1).
# day, month, year, place, symbol: từng chỗ trống trên dòng số và dòng ngày (chỗ ghi ngày, tháng, năm, địa danh, ký hiệu
# sau dấu "/"), để bản scan và ảnh ghi số, ngày mà không cần OCR đọc đúng chữ "tháng", "năm" (issue #54). Chỉ trang đã
# khoanh tay năm loại này mới mang nhãn của chúng (SLOTS); trang khác không phạt model ở các loại đó.
LABELS = ("sign", "seal", "number", "date", "initial", "ref", "seam", "mark", "day", "month", "year", "place", "symbol")
LABELS_V1 = LABELS[:6]
SLOTS = LABELS[8:]
MM = pdf_text.DPI / 25.4


def image_objects(page) -> list[tuple]:
    """Ảnh nhúng trong trang, trừ ảnh phủ gần hết trang (bản scan, ảnh nền), kèm khung pixel và tỉ lệ mực đỏ."""
    scale = pdf_text.DPI / 72
    width, height = page.get_size()
    found = []
    for obj in page.get_objects(max_depth=5):
        if obj.type != raw.FPDF_PAGEOBJ_IMAGE:
            continue
        left, bottom, right, top = obj.get_bounds()
        if right - left > 0.7 * width and top - bottom > 0.5 * height:
            continue
        box = [left * scale, (height - top) * scale, right * scale, (height - bottom) * scale]
        try:
            pixels = np.asarray(obj.get_bitmap(render=False).to_pil().convert("RGB")).astype(int)
        except Exception:  # ảnh mã hoá kiểu pdfium không giải được thì bỏ qua, không đoán màu
            continue
        ink = pixels.sum(axis=2) < 600
        red = ink & (pixels[..., 0] > pixels[..., 1] + 60) & (pixels[..., 0] > pixels[..., 2] + 60)
        found.append((obj, box, float(red.sum() / max(ink.sum(), 1)), int(ink.sum())))
    return found


def signature_images(page, lines: list[dict], signer: str) -> list[tuple]:
    """Ảnh chữ ký và ảnh con dấu mà phần mềm ký số dán vào trang, dạng (đối tượng, nhãn, khung). Ảnh không đỏ là chữ ký,
    phần lớn mực đỏ là con dấu. Phụ lục hay có hình minh hoạ, nên một ảnh chỉ được nhận khi rộng 12-90 mm và ngay dưới
    nó (trong 35 mm) có dòng họ tên người ký. lines: dòng lớp text của trang; bản scan không
    có lớp text thì không nhận ảnh nào."""
    found = []
    for obj, box, red, ink in image_objects(page):
        wide = (box[2] - box[0]) / MM
        if ink == 0 or not 12 <= wide <= 90 or not name_below(box, lines, signer):
            continue
        found.append((obj, "seal" if red > 0.5 else "sign", [round(v, 1) for v in box]))
    return found


NAME_WORD = re.compile(r"^[A-ZĐÀ-Ỹ][a-zà-ỹđ]+$")


def looks_like_name(text: str) -> bool:
    """Dòng chỉ có họ tên người: 2-5 tiếng, mỗi tiếng viết hoa chữ đầu."""
    words = unicodedata.normalize("NFC", text).split()
    return 2 <= len(words) <= 5 and all(NAME_WORD.match(w) for w in words)


def name_below(box, lines: list[dict], signer: str) -> bool:
    key = squash(signer) if signer else ""
    for line in lines:
        top = line["box"][1]
        if not (box[3] - 10 * MM <= top <= box[3] + 35 * MM):
            continue
        if line["box"][2] < box[0] - 10 * MM or line["box"][0] > box[2] + 10 * MM:
            continue
        text = line["text"].split("|")[-1].strip()
        if (len(key) > 4 and key in squash(text)) or looks_like_name(text):
            return True
    return False


def bbox(mask, x0: int, y0: int) -> list[float] | None:
    ys, xs = np.nonzero(mask)
    if len(xs) == 0:
        return None
    return [float(x0 + xs.min()), float(y0 + ys.min()), float(x0 + xs.max() + 1), float(y0 + ys.max() + 1)]


def has_widgets(page) -> bool:
    for k in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, k)
        kind = raw.FPDFAnnot_GetSubtype(annot)
        raw.FPDFPage_CloseAnnot(annot)
        if kind == raw.FPDF_ANNOT_WIDGET:
            return True
    return False


def widgets(page, signed, unsigned) -> list[dict]:
    """Ô ký số (widget annotation) phần mềm ký đặt lên trang: chữ ký, con dấu, ô số, ô ngày, ký nháy, dòng thông tin
    người ký ở lề trên. signed, unsigned: ảnh trang vẽ ở pdf_text.DPI có và không có form. Mực của một ô là các điểm đổi
    màu giữa hai ảnh. Một ô có khi chứa cả con dấu lẫn chữ ký đè lên nhau, nên mực được tách theo màu: đỏ hay hồng (dấu
    đỏ in nhạt ra hồng) là mực dấu, còn lại là mực chữ."""
    scale = pdf_text.DPI / 72
    height = page.get_size()[1]
    on, off = np.asarray(signed).astype(int), np.asarray(unsigned).astype(int)
    found = []
    for k in range(raw.FPDFPage_GetAnnotCount(page.raw)):
        annot = raw.FPDFPage_GetAnnot(page.raw, k)
        try:
            if raw.FPDFAnnot_GetSubtype(annot) != raw.FPDF_ANNOT_WIDGET:
                continue
            rect = raw.FS_RECTF()
            raw.FPDFAnnot_GetRect(annot, rect)
        finally:
            raw.FPDFPage_CloseAnnot(annot)
        box = [rect.left * scale, (height - rect.top) * scale, rect.right * scale, (height - rect.bottom) * scale]
        x0, y0 = max(int(box[0]), 0), max(int(box[1]), 0)
        x1, y1 = int(np.ceil(box[2])), int(np.ceil(box[3]))
        a, b = on[y0:y1, x0:x1], off[y0:y1, x0:x1]
        if a.size == 0:
            continue
        changed = np.abs(a - b).sum(axis=2) > 60
        if changed.sum() < 20:
            continue
        r, g, bl = a[..., 0], a[..., 1], a[..., 2]
        reddish = changed & (r > g + 25) & (r > bl + 8) & (a.sum(axis=2) < 690)
        # mực chữ: đen hay xanh; viền con dấu ra màu tím xám nên không tính
        dark = changed & ~reddish & ((a.sum(axis=2) < 450) | ((bl > r + 20) & (a.sum(axis=2) < 600)))
        found.append({"box": [round(v, 1) for v in box], "ink": bbox(changed, x0, y0),
                      "red_ink": bbox(reddish, x0, y0), "red": int(reddish.sum()),
                      "dark_ink": bbox(dark, x0, y0), "dark": int(dark.sum())})
    return found


def size_mm(box) -> tuple[float, float]:
    return (box[2] - box[0]) / MM, (box[3] - box[1]) / MM


def neighbours(ink, lines: list[dict]) -> tuple[list[dict], list[dict], list[dict]]:
    """Các mẩu chữ cùng hàng với ô: mẩu chứa ô, chuỗi mẩu liền bên trái và chuỗi mẩu liền bên phải. Hai mẩu liền nhau khi
    cách nhau dưới 30 mm, nên cột trái và cột phải của phần đầu trang (dòng số, dòng ngày) không dính vào nhau."""
    # cùng hàng: dòng chứa tâm ô theo chiều dọc; không có thì dòng chồng lên ô sau khi nới ô thêm nửa chiều cao mỗi phía,
    # vì chữ số phần mềm ký điền có khi nằm lệch hẳn lên trên dòng chữ
    # (chỉ xét dòng cách ô dưới 30 mm theo chiều ngang, để dòng số ở cột trái không thành hàng của ô ngày ở cột phải)
    cy, pad = (ink[1] + ink[3]) / 2, 0.5 * (ink[3] - ink[1])
    near = [l for l in lines if l["box"][0] - 30 * MM <= ink[2] and l["box"][2] + 30 * MM >= ink[0]]
    row = [l for l in near if l["box"][1] - 3 <= cy <= l["box"][3] + 3] or         [l for l in near if min(l["box"][3], ink[3] + pad) - max(l["box"][1], ink[1] - pad) > 0]
    row.sort(key=lambda l: l["box"][0])
    inside = [l for l in row if l["box"][0] - 2 * MM <= ink[0] and l["box"][2] >= ink[2] - 2 * MM]
    if inside:
        return inside, [], []
    left, right = [], []
    edge = ink[0]
    for line in reversed([l for l in row if l["box"][2] <= ink[0] + 2 * MM]):
        if edge - line["box"][2] > 30 * MM or len(left) == 3:
            break
        left.insert(0, line)
        edge = line["box"][0]
    edge = ink[2]
    for line in [l for l in row if l["box"][0] >= ink[2] - 2 * MM]:
        if line["box"][0] - edge > 30 * MM or len(right) == 2:
            break
        right.append(line)
        edge = line["box"][2]
    return [], left, right


def lines_above(ink, lines: list[dict], count: int = 2) -> list[dict]:
    """Tối đa count dòng ngay phía trên ô (trong 25 mm, chồng lên ô theo chiều ngang), để biết ô có thuộc dòng
    "(Ban hành kèm theo ...)" viết thành hai dòng không."""
    above = [l for l in lines if ink[1] - 25 * MM <= l["box"][1] and l["box"][3] <= ink[1] + 2
             and l["box"][0] <= ink[2] + 30 * MM and l["box"][2] >= ink[0] - 30 * MM]
    return sorted(above, key=lambda l: l["box"][1])[-count:]


def opens_attachment(lines: list[dict]) -> bool:
    """Có dòng mở ngoặc "(Kèm theo ...", "(Ban hành kèm theo ..." của phụ lục. Thân bài cũng hay có chữ "ban hành kèm
    theo" nhưng không mở ngoặc ở đầu dòng."""
    return any(fold(l["text"]).lstrip().startswith("(") and "kem theo" in fold(l["text"]) for l in lines)


def classify_widget(widget: dict, page_size: tuple[float, float], lines: list[dict],
                    first_page: bool = True) -> list[tuple[str, list[float]]]:
    """Các nhãn (sign, seal, number, date, initial, ref) cùng khung mực của một ô. lines: dòng lớp text của trang; bản scan
    không có thì xét theo vị trí: ô chữ ở 40% phía trên trang, nửa trái là ô số, nửa phải là ô ngày.

    Ô chữ (mực chữ nhỏ) chia theo các mẩu chữ liền nó trên cùng hàng (neighbours):
    - không có chữ liền bên phải, chữ bên trái không dừng ở "ngày", "tháng", "năm", "số": ký nháy (sau "./.", sau "Lưu: VT");
    - dòng "(Kèm theo Thông tư số ... ngày ...)" của phụ lục, có khi xuống hai dòng: ô nằm trong một dòng có cả "số" lẫn
      "ngày", hay dòng đó hoặc hai dòng trên nó có "kèm theo"; không xét ở phần đầu trang 1;
    - "<địa danh>, ngày ... tháng ...", hay "ngày ... tháng" ở phần đầu trang 1: ô ngày ban hành. Ngày hiệu lực trong thân
      bài ("kể từ ngày ... tháng ...") không phải ô ngày nên bỏ;
    - "Số: ...": ô số."""
    width, height = page_size
    out = []
    # con dấu thật rộng 32-42 mm; dấu nhỏ chừng 15-20 mm cạnh dòng "Ký bởi: ..." ở lề trên là hình trang trí của chữ ký
    # số cơ quan, không phải chỗ đóng dấu
    if widget["red"] >= 200 and min(size_mm(widget["red_ink"])) >= 25:
        out.append(("seal", widget["red_ink"]))
    elif widget["box"][1] < 0.03 * height:  # dòng "Người ký: ..., Thời gian ký: ..." ở lề trên
        return []
    if widget["dark"] < 30:
        return out
    # ô con dấu có lẫn ít mực chữ (chỗ dấu đè lên chữ ký nằm dưới nó) thì không tính là ô chữ ký; nhưng chữ ký nét mảnh
    # chung ô với dấu thì ít mực mà chìa ra ngoài dấu, nên vẫn nhận
    if out:
        red, dark = widget["red_ink"], widget["dark_ink"]
        sticks_out = max(red[0] - dark[0], dark[2] - red[2], dark[3] - red[3]) >= 10 * MM
        if widget["dark"] < 0.3 * widget["red"] and not sticks_out:
            return out
    ink = widget["dark_ink"]
    wide, tall = size_mm(ink)
    # chữ ký: to và nhiều mực; dấu nét ngang mảnh cạnh chức vụ (văn bản của vài cơ quan) dài mà thấp, không phải chữ ký
    if (wide >= 22 or tall >= 18) and tall >= 6 and widget["dark"] >= 400:
        # trang 1 có quốc huy, logo ở phần trên; trang sau thì khối ký có thể nằm cao
        if ink[1] > 0.2 * height or not first_page:
            out.append(("sign", ink))
        return out
    inside, left, right = neighbours(ink, lines)
    text = fold(" ".join(" ".join(l["text"].split()) for l in inside + left + right))
    if inside:
        # lớp text không cho vị trí từng chữ trong dòng, nên ước phần chữ đứng trước ô theo tỉ lệ chiều ngang
        line = inside[0]
        share = (ink[0] - line["box"][0]) / max(line["box"][2] - line["box"][0], 1)
        before = fold(" ".join(line["text"][:round(share * len(line["text"]))].split()))
    else:
        before = fold(" ".join(left[-1]["text"].split())) if left else ""
    before = re.sub(r"[\s.…]+$", "", before)  # "năm ..." để trống chờ điền vẫn là chữ "năm"
    header = first_page and ink[1] < 0.4 * height
    if not inside and not right and left and not re.search(r"(ngay|thang|nam|so)\s*:?$", before):
        out.append(("initial", ink))
    # "Số:" có dấu hai chấm, dòng phụ lục viết "Thông tư số" không có; phần đầu trang 1 thì chỉ có thể là ô số (phần chữ
    # trước ô ước theo tỉ lệ nên có khi hụt mất dấu hai chấm)
    elif re.search(r"(^|\s)so\s*:$", before) or header and re.search(r"(^|\s)so\s*:?$", before):
        out.append(("number", ink))
    elif not header and (inside and re.search(r"(^|\s)so(?![a-z])", text) and "ngay" in text
                         or opens_attachment(lines_above(ink, lines) + inside + left)
                         and re.search(r"(^|\s)(so|ngay)(?![a-z])", text)):
        out.append(("ref", ink))
    elif DATE.search(text) or (header and re.search(r"ngay.*thang|thang.*nam", text)):
        out.append(("date", ink))
    elif NUMBER.search(text) or re.search(r"(^|\s)so\s*:", text):
        out.append(("number", ink))
    elif not lines and ink[1] < 0.4 * height:
        out.append(("number" if (ink[0] + ink[2]) / 2 < 0.5 * width else "date", ink))
    elif not inside and not left and not right and (ink[1] > 0.25 * height or not first_page) and wide >= 4:
        out.append(("initial", ink))
    return out


def merge(boxes: list[dict]) -> list[dict]:
    """Gộp khung cùng nhãn chồng lên nhau (cùng một con dấu hay chữ ký bị cắt ra ở hai ô kề nhau)."""
    def joins(a, b) -> bool:
        if a["label"] != b["label"]:
            return False
        if a["label"] in ("sign", "seal", "initial"):
            return overlap(a["box"], b["box"]) > 0
        if a["label"] in ("number", "date", "ref"):  # ô ngày, ô tháng, ô năm trên cùng dòng gộp thành một ô ngày
            tall = min(a["box"][3] - a["box"][1], b["box"][3] - b["box"][1])
            same_row = min(a["box"][3], b["box"][3]) - max(a["box"][1], b["box"][1]) > 0.5 * tall
            gap = max(a["box"][0], b["box"][0]) - min(a["box"][2], b["box"][2])
            return same_row and gap < 60 * MM
        return False

    # mực chữ của trang nằm dưới con dấu cũng đổi màu khi dấu được vẽ, nên có khi thành một ô ký nháy giả trong lòng dấu
    seals = [b["box"] for b in boxes if b["label"] == "seal"]
    boxes = [b for b in boxes if b["label"] != "initial" or not any(
        overlap(b["box"], s) > 0.5 * (b["box"][2] - b["box"][0]) * (b["box"][3] - b["box"][1]) for s in seals)]
    out: list[dict] = []
    for item in sorted(boxes, key=lambda b: b["source"] != "image"):
        for other in out:
            if joins(other, item):
                other["box"] = [min(other["box"][0], item["box"][0]), min(other["box"][1], item["box"][1]),
                                max(other["box"][2], item["box"][2]), max(other["box"][3], item["box"][3])]
                break
        else:
            out.append(dict(item))
    # hai khung chữ ký mà một khung nhỏ hơn hẳn và không dính con dấu: khung nhỏ là dấu nét ngang cạnh chức vụ, không phải
    # chữ ký thứ hai (văn bản liên tịch có hai chữ ký cỡ ngang nhau nên không bị đổi)
    signs = [b for b in out if b["label"] == "sign"]
    if len(signs) > 1:
        largest = max(area(b["box"]) for b in signs)
        for b in signs:
            if area(b["box"]) < 0.35 * largest and not any(overlap(b["box"], s) > 0 for s in seals):
                b["label"] = "initial"
    return out


def area(box) -> float:
    return (box[2] - box[0]) * (box[3] - box[1])


def unsure(boxes: list[dict]) -> list[str]:
    """Loại khung không tin được trên trang: có văn bản đặt ký nháy và chữ ký chung một ô, khung chữ ký khi đó trùm lên cả
    dòng chức vụ, nên trang có ký nháy chồng lên khung chữ ký thì không dùng khung chữ ký."""
    signs = [b["box"] for b in boxes if b["label"] == "sign"]
    initials = [b["box"] for b in boxes if b["label"] == "initial"]
    return ["sign"] if any(overlap(i, s) > 0 for i in initials for s in signs) else []


def erase(page, objects) -> None:
    """Bỏ các đối tượng khỏi trang, để vẽ lại ra bản chưa ký."""
    for obj in objects:
        page.remove_obj(obj)
    page.gen_content()


NUMBER = re.compile(r"^\s*so\s*[:.]")
DATE = re.compile(r",\s*ngay(?![a-z]).*thang.*nam")


def header_lines(lines: list[dict], height: float) -> dict:
    """Dòng số và dòng ngày ở 40% phía trên trang đầu. lines: {"text", "box"} với box pixel.
    Dòng số mở đầu bằng "Số:" ở nửa trái; dòng ngày dạng "<địa danh>, ngày ... tháng ... năm" ở nửa phải."""
    out = {}
    for line in lines:
        if line["box"][1] > 0.4 * height:
            continue
        text = fold(" ".join(line["text"].split()))
        if "number" not in out and NUMBER.search(text):
            out["number"] = line["box"]
        if "date" not in out and DATE.search(text):
            out["date"] = line["box"]
    return out


def squash(text: str) -> str:
    return re.sub(r"\s+", "", fold(text))


def rule_sign_zone(lines: list[dict], names: list[str], width: float, height: float) -> list[float] | None:
    """Luật đặt vùng ký chính của hệ thống quản lý văn bản (SignPlacer.mainSign), port sang Python trên các dòng của trang
    ký. Ô ký mặc định 60x25 mm; khoảng trống hẹp hơn thì thu nhỏ giữ tỉ lệ tới 65%.
    1. Dòng cuối có họ tên người ký: ô nằm giữa dòng gần nhất phía trên (trùm tâm, trong 60 mm) và dòng họ tên.
    2. Không thấy họ tên: khối chức vụ in hoa ở nửa phải, ô nằm dưới khối đó, trên dòng kế tiếp.
    3. Không có nữa: chỗ trống không đè chữ ở cột phải rồi cột trái, từ trên xuống.
    Bỏ bước tìm trang ký vì ở đây đã biết trang."""
    sign_w, sign_h = 60 * MM, 25 * MM

    def between(cx, top, bottom):
        gap = bottom - top
        k = 1 if gap >= sign_h else max(0.65, gap / sign_h)
        w, h = sign_w * k, sign_h * k
        y = bottom - min(1 * MM, gap - h) - h if gap >= h else top + (gap - h) / 2
        x = min(max(cx - w / 2, 0), max(0, width - w))
        y = min(max(y, 0), max(0, height - h))
        return [round(x, 1), round(y, 1), round(x + w, 1), round(y + h, 1)]

    def covers(line, cx):
        return line["box"][0] - 5 <= cx <= line["box"][2] + 5

    for name in names:
        key = squash(name)
        if len(key) <= 3:
            continue
        for line in reversed(lines):
            if key not in squash(line["text"]):
                continue
            cx = (line["box"][0] + line["box"][2]) / 2
            name_top = line["box"][1]
            above = [o for o in lines if o is not line and o["box"][3] < name_top and name_top - o["box"][3] < 60 * MM
                     and covers(o, cx)]
            bottom = name_top - 1
            top = max(o["box"][3] for o in above) + 3 if above else bottom - sign_h - 2 * MM
            return between(cx, top, bottom)
    # khối chức vụ in hoa ở nửa phải: các dòng liền nhau toàn chữ hoa, có ít nhất hai chữ cái
    titles = [l for l in lines if l["box"][0] > 0.4 * width and sum(c.isalpha() for c in l["text"]) >= 2
              and l["text"].upper() == l["text"] and l["box"][1] > 0.3 * height]
    if titles:
        first = titles[0]
        block = [first]
        for line in titles[1:]:
            if line["box"][1] - block[-1]["box"][3] < 1.5 * (block[-1]["box"][3] - block[-1]["box"][1]):
                block.append(line)
        cx = (min(l["box"][0] for l in block) + max(l["box"][2] for l in block)) / 2
        day = max(l["box"][3] for l in block)
        below = [l for l in lines if day + 1 < l["box"][1] < day + 45 * MM and covers(l, cx)
                 and not l["text"].strip().startswith("(")]
        top = day + 3
        bottom = min(l["box"][1] for l in below) - 1 if below else top + sign_h + 2 * MM
        return between(cx, top, bottom)
    for x in (width - 15 * MM - sign_w, 30 * MM):
        y = 0.3 * height
        while y + sign_h <= height - 10 * MM:
            box = [x, y, x + sign_w, y + sign_h]
            if not any(overlap(box, l["box"]) > 0 for l in lines):
                return [round(v, 1) for v in box]
            y += 4 * MM
    return None


def rule_seal(sign: list[float]) -> list[float]:
    """Mốc cho con dấu theo Nghị định 30/2020: dấu đóng trùm lên khoảng một phần ba chữ ký về phía bên trái. Dấu tròn
    đường kính 36 mm, tâm ở giữa một phần ba bên trái của ô ký, ngang tâm ô ký."""
    size = 36 * MM
    cx, cy = sign[0] + (sign[2] - sign[0]) / 6, (sign[1] + sign[3]) / 2
    return [round(cx - size / 2, 1), round(cy - size / 2, 1), round(cx + size / 2, 1), round(cy + size / 2, 1)]


def rule_initial(lines: list[dict], width: float) -> list[float] | None:
    """Luật ký nháy của hệ thống (SignPlacer.initial): ô 24x12 mm ngay sau dấu "./." cuối nội dung, phía trên "Nơi nhận";
    không có "./." thì sau dòng chữ cuối cùng phía trên "Nơi nhận"."""
    recipients = [l["box"][1] for l in lines if re.match(r"^\s*noi nhan", fold(l["text"]))]
    limit = min(recipients) if recipients else float("inf")
    above = [l for l in lines if l["box"][3] <= limit + 1]
    # lớp text hay tách dấu kết thúc thành "./ .", nên bỏ khoảng trắng rồi mới so
    marks = [l for l in above if re.sub(r"\s+", "", l["text"]).endswith("./.")]
    mark = max(marks or above, key=lambda l: l["box"][3], default=None)
    if mark is None:
        return None
    w, h = 24 * MM, 12 * MM
    x = min(mark["box"][2] + 2, width - 8 * MM - w)
    y = max(0.0, (mark["box"][1] + mark["box"][3]) / 2 - h / 2 + 1 * MM)
    return [round(x, 1), round(y, 1), round(x + w, 1), round(y + h, 1)]


def overlap(a, b) -> float:
    """Diện tích phần chung của hai khung."""
    return max(0.0, min(a[2], b[2]) - max(a[0], b[0])) * max(0.0, min(a[3], b[3]) - max(a[1], b[1]))


def iou(a, b) -> float:
    inter = overlap(a, b)
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0
