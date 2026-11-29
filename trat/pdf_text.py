"""Đọc lớp text của PDF ra các mẩu chữ có box, cùng hệ toạ độ với ảnh trang vẽ ở DPI."""
import unicodedata

import pypdfium2

from trat.layout_rules import Piece

DPI = 150


def render(page, dpi: int = DPI):
    return page.render(scale=dpi / 72).to_pil().convert("RGB")


def pieces(page, dpi: int = DPI) -> list[Piece]:
    """Gom ký tự thành từ, mỗi từ một mẩu, giữ box đúng của từng ký tự. PDF đặt gốc toạ độ ở góc dưới bên trái
    và tính bằng point (1/72 inch), nên phải lật trục y và nhân tỉ lệ."""
    scale = dpi / 72
    height = page.get_size()[1]
    textpage = page.get_textpage()
    words, chars, boxes = [], "", []

    def flush():
        if chars:
            box = (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))
            words.append(Piece(unicodedata.normalize("NFC", chars), box, [(b[0], b[2]) for b in boxes]))

    for i in range(textpage.count_chars()):
        char = textpage.get_text_range(i, 1)
        if not char.strip():
            flush()
            chars, boxes = "", []
            continue
        left, bottom, right, top = textpage.get_charbox(i)
        box = (left * scale, (height - top) * scale, right * scale, (height - bottom) * scale)
        # ký tự cách xa ký tự trước, hay sang dòng khác, thì là từ mới dù PDF không ghi dấu cách
        if boxes and (box[0] - boxes[-1][2] > 0.3 * (box[3] - box[1]) or box[0] < boxes[-1][0]
                      or abs((box[1] + box[3]) / 2 - (boxes[-1][1] + boxes[-1][3]) / 2) > (box[3] - box[1])):
            flush()
            chars, boxes = "", []
        chars += char
        boxes.append(box)
    flush()
    return words


def has_good_text(page) -> bool:
    """Bản scan không có lớp text, có bản chỉ có lớp text do máy OCR sai (mất dấu), nên đòi thấy chữ "CỘNG"."""
    text = page.get_textpage().get_text_range().upper()
    return "CỘNG" in text


def open_pdf(path, forms: bool = False) -> pypdfium2.PdfDocument:
    """forms=True thì render vẽ cả form widget. Văn bản ký số ghi số và ngày vào ô chữ ký (widget), không vào lớp text
    hay nội dung trang, nên thiếu bước này thì ảnh trang để trống hai chỗ đó. Mặc định tắt, vì pdf_lines lấy label từ
    lớp text: ảnh có số mà label để trống thì dataset sai."""
    pdf = pypdfium2.PdfDocument(str(path))
    if forms:
        pdf.init_forms()  # pdfium chỉ nạp form khi gọi trước lúc mở trang
    return pdf
