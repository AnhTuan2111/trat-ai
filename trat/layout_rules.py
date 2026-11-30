"""Luật tìm chỗ điền số văn bản và ngày tháng, dùng chung cho hai đường:
đọc lớp text của PDF (pdf_text.py) và OCR ảnh (find_fields.py).

Đầu vào là các mẩu chữ có box, toạ độ pixel, gốc ở góc trên bên trái trang.
Theo Nghị định 30/2020, dòng "Số:" nằm dưới tên cơ quan (nửa trái), dòng
"<địa danh>, ngày ... tháng ... năm" nằm dưới Quốc hiệu (nửa phải), cả hai ở phần đầu trang.
"""
import re
import unicodedata
from dataclasses import dataclass

import numpy as np

# đo trên 21 văn bản thật: sau "Số:" hay "ngày" đã điền thì khoảng trắng tới chữ kế tiếp dưới 0,9 chiều cao dòng,
# để trống chờ điền thì từ 1,6 trở lên
BLANK_GAP = 1.25

# phần đầu trang chứa tên cơ quan, Quốc hiệu, số và ngày; phần thân "Căn cứ ... số 31/2024" nằm dưới mốc này
HEADER_RATIO = 0.3


@dataclass
class Piece:
    text: str
    box: tuple[float, float, float, float]  # x0, y0, x1, y1
    # toạ độ x của từng ký tự, có khi đọc từ lớp text PDF; OCR không có thì ước theo tỉ lệ
    xs: list[tuple[float, float]] | None = None
    # khung nghiêng (dấu đóng chéo); box vẫn là hình chữ nhật bao quanh nên cao bất thường, không gộp hàng theo box được
    tilted: bool = False


@dataclass
class Row:
    """Một hàng chữ, giữ toạ độ x của từng ký tự để biết chữ nào nằm ở đâu."""
    pieces: list[Piece]
    text: str  # chữ đã bỏ dấu, viết thường, cùng độ dài với xs
    xs: list[tuple[float, float]]
    box: tuple[float, float, float, float]

    @property
    def height(self) -> float:
        return self.box[3] - self.box[1]


def plain_char(char: str) -> str:
    """Bỏ dấu một ký tự, viết thường, để luật vẫn khớp khi OCR đọc sai dấu ("Sô:", "ngay")."""
    if char in "đĐ":
        return "d"
    return unicodedata.normalize("NFD", char)[0].lower() if char.strip() else " "


def make_row(pieces: list[Piece]) -> Row:
    pieces = sorted(pieces, key=lambda p: p.box[0])
    height = sorted(p.box[3] - p.box[1] for p in pieces)[len(pieces) // 2]
    text, xs = "", []
    for piece in pieces:
        chars = unicodedata.normalize("NFC", piece.text)
        x0, _, x1, _ = piece.box
        # mẩu cách mẩu trước một khoảng thì chèn dấu cách; lớp text PDF hay cắt giữa chữ ("S", "ố", ":")
        if xs and x0 - xs[-1][1] > 0.25 * height and not text.endswith(" "):
            text += " "
            xs.append((xs[-1][1], x0))
        width = (x1 - x0) / max(len(chars), 1)
        for i, char in enumerate(chars):
            text += plain_char(char)
            xs.append(piece.xs[i] if piece.xs and len(piece.xs) == len(chars) else (x0 + i * width, x0 + (i + 1) * width))
    box = (min(p.box[0] for p in pieces), min(p.box[1] for p in pieces),
           max(p.box[2] for p in pieces), max(p.box[3] for p in pieces))
    return Row(pieces, text, xs, box)


def rows(pieces: list[Piece], page_width: float) -> list[Row]:
    """Gom mẩu chữ thành hàng, nửa trái và nửa phải gom riêng vì dòng số và dòng ngày nằm cùng một hàng."""
    result = []
    for left_half in (True, False):
        side = [p for p in pieces if ((p.box[0] + p.box[2]) / 2 < page_width / 2) == left_half]
        side.sort(key=lambda p: (p.box[1] + p.box[3]) / 2)
        current: list[Piece] = []
        for piece in side:
            if current:
                last = current[-1]
                overlap = min(last.box[3], piece.box[3]) - max(last.box[1], piece.box[1])
                height = min(last.box[3] - last.box[1], piece.box[3] - piece.box[1])
                if overlap < 0.5 * height:
                    result.append(make_row(current))
                    current = []
            current.append(piece)
        if current:
            result.append(make_row(current))
    return result


def ink_words(image, row: Row) -> list[tuple[int, int]]:
    """Trên ảnh, chia hàng thành từng từ theo cột có mực: khe hẹp (giữa hai chữ cái) thì nối, khe rộng
    hơn một phần tư chiều cao dòng (giữa hai từ, đo được từ 0,37 trở lên) thì tách. Trả về (x đầu, x cuối) của mỗi từ."""
    x0, y0, x1, y1 = (int(v) for v in row.box)
    strip = np.asarray(image.convert("L").crop((x0, y0, x1, y1)))
    # cột có từ hai điểm tối trở lên mới tính là có mực, để chấm nhiễu của bản scan không lấp khoảng trống
    inked = (strip < 140).sum(axis=0) >= max(2, int(0.06 * row.height))
    word_gap = max(int(0.25 * row.height), 3)
    words, i = [], 0
    while i < len(inked):
        if not inked[i]:
            i += 1
            continue
        j = i
        while True:
            while j < len(inked) and inked[j]:
                j += 1
            k = j
            while k < len(inked) and not inked[k]:
                k += 1
            if k < len(inked) and k - j < word_gap:
                j = k
                continue
            break
        words.append((x0 + i, x0 + j))
        i = j
    return words


def ink_gap_after(image, row: Row, x_guess: float) -> tuple[float, float]:
    """Đường OCR chỉ ước được vị trí chữ theo tỉ lệ, model còn hay bịa chữ trên khoảng trống. Nên lấy từ trên ảnh
    có đuôi gần x_guess nhất, trả về (x cuối từ đó, khoảng trắng tới từ kế tiếp)."""
    words = ink_words(image, row)
    if not words:
        return x_guess, 0.0
    k = min(range(len(words)), key=lambda i: abs(words[i][1] - x_guess))
    gap = words[k + 1][0] - words[k][1] if k + 1 < len(words) else float("inf")
    return float(words[k][1]), float(gap)


def point_after(row: Row, pattern: str) -> tuple[float, float, int] | None:
    found = re.search(pattern, row.text)
    if not found:
        return None
    x = row.xs[found.end() - 1][1]
    return x, (row.box[1] + row.box[3]) / 2, found.end()


def find_fields(pieces: list[Piece], page_width: float, page_height: float, image=None) -> dict:
    """image chỉ truyền ở đường OCR, để đo khoảng trống bằng điểm ảnh thay vì tin chữ model đọc."""
    header = [p for p in pieces if p.box[1] < page_height * HEADER_RATIO]
    result: dict = {"number": None, "date": None}
    header_rows = rows(header, page_width)
    # Quốc hiệu là mốc: trang không có nó (phụ lục, văn bản hợp nhất) thì dòng "ngày ... tháng" chỉ là chữ trong câu
    # bỏ dấu cách trước khi so: có PDF in đậm không ghi dấu cách, có dòng bị cắt đôi ở giữa trang
    anchor = next((row for row in header_rows
                   if "conghoaxahoi" in row.text.replace(" ", "") or "chunghiavietnam" in row.text.replace(" ", "")), None)
    if anchor is None:
        return result
    near = 0.12 * page_height
    for row in header_rows:
        if not (anchor.box[1] - near < row.box[1] < anchor.box[3] + near):
            continue
        on_left = (row.box[0] + row.box[2]) / 2 < page_width / 2
        if result["number"] is None and on_left and re.match(r"\s*s[o0]\s*[:;.]?\s*(?=[/\d ]|$)", row.text):
            x, y, index = point_after(row, r"s[o0]\s*[:;.]?")
            if image is not None:
                # đường OCR: chữ model đọc trên khoảng trống không tin được, nên xét khoảng trắng trên ảnh
                x, gap = ink_gap_after(image, row, x)
                filled = gap < BLANK_GAP * row.height
            else:
                # lớp text PDF đúng từng chữ: có chữ số trước dấu "/" đầu tiên là đã có số
                filled = bool(re.search(r"\d", row.text[index:].split("/", 1)[0]))
            result["number"] = {"box": row.box, "point": (x, y), "filled": filled,
                                "text": " ".join(p.text for p in row.pieces)}
        if result["date"] is None and not on_left and "ngay" in row.text and "thang" in row.text:
            x, y, index = point_after(row, r"ngay")
            month = point_after(row, r"thang")
            month_point = month[:2]
            if image is not None:
                x, gap = ink_gap_after(image, row, x)
                month_point = (ink_gap_after(image, row, month[0])[0], month[1])
                filled = gap < BLANK_GAP * row.height
            else:
                filled = row.text[index:].lstrip()[:1].isdigit()
            result["date"] = {"box": row.box, "point": (x, y), "month_point": month_point, "filled": filled,
                              "text": " ".join(p.text for p in row.pieces)}
    return result
