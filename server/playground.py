"""Chạy thử một model trat-* trên tệp người dùng tải lên (trang Chạy thử, issue #9).

Đầu vào dựng như hệ thống quản lý văn bản dựng trước khi gọi /v1, để kết quả trên web giống kết quả khi chạy thật:
    trat-ocr          ảnh của trang đang xem
    trat-extract      PDF có lớp text thì lấy lớp text (tối đa 20 trang); bản scan hay ảnh thì OCR trang đầu và trang
                      cuối trước, vì trích thông tin chỉ cần hai trang đó
    trat-classify     như trat-extract, chữ đó làm phần dự thảo, trích yếu để trống
    trat-sign-layout  tối đa 6 trang (trang 1, trang đang xem, hai trang cuối), mỗi trang kèm ảnh JPEG 100 dpi và các
                      dòng chữ của lớp text theo phần trăm trang; bản scan không có dòng nào, vì hệ thống không OCR trước
                      khi gọi (issue #31)
Kết quả gồm output hệ thống sẽ nhận, request tương ứng (để trang web dựng lệnh curl), thời gian từng bước và các khung
để vẽ lên ảnh trang. Chạy thử không ghi vào bảng api_calls, vì đó là số liệu của request thật.
"""
import json
import time

from PIL import Image

from trat import pdf_text
from trat.layout_rules import Piece
from trat.signlayout import host_jpeg
from trat.textlines import to_lines

from . import provider

MAX_TEXT_PAGES = 20
MAX_LAYOUT_PAGES = 6  # hệ thống gửi trat-sign-layout tối đa 6 trang ứng viên


def rows_of(pieces: list[Piece]) -> list[list[Piece]]:
    """Gom mẩu chữ thành hàng (chồng nhau theo chiều dọc), rồi tách cột khi hai mẩu cách xa nhau, như cách hệ thống
    dựng các dòng gửi cho trat-sign-layout."""
    rows: list[list[Piece]] = []
    for piece in sorted(pieces, key=lambda q: (q.box[1] + q.box[3]) / 2):
        if rows:
            last = rows[-1][-1]
            overlap = min(last.box[3], piece.box[3]) - max(last.box[1], piece.box[1])
            if overlap > 0.5 * min(last.box[3] - last.box[1], piece.box[3] - piece.box[1]):
                rows[-1].append(piece)
                continue
        rows.append([piece])
    lines = []
    for row in rows:
        row.sort(key=lambda q: q.box[0])
        height = max(q.box[3] - q.box[1] for q in row)
        current = [row[0]]
        for a, b in zip(row, row[1:]):
            if b.box[0] - a.box[2] > 3 * height:
                lines.append(current)
                current = []
            current.append(b)
        lines.append(current)
    return lines


def layout_page(number: int, pieces: list[Piece], width: int, height: int) -> tuple[dict, dict]:
    """Một trang theo khuôn trat-sign-layout, kèm khung pixel của từng dòng để vẽ lên ảnh."""
    lines, boxes = [], {}
    for k, row in enumerate(rows_of(pieces)):
        text = " ".join(q.text for q in row).strip()
        if not text:
            continue
        box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row), max(q.box[3] for q in row)]
        line_id = f"p{number}.l{k + 1}"
        boxes[line_id] = (number, box)
        lines.append({"id": line_id, "text": text, "size": 13, "upper": text.isupper(),
                      "box": [round(box[0] * 100 / width, 1), round(box[1] * 100 / height, 1),
                              round(box[2] * 100 / width, 1), round(box[3] * 100 / height, 1)]})
    return {"page": number, "hasText": True, "lines": lines}, boxes


def layout_pages(count: int, page: int) -> list[int]:
    """Trang gửi cho trat-sign-layout (đếm từ 0): trang 1, trang đang xem thay cho trang ký, hai trang cuối."""
    return sorted({0, page, max(count - 2, 0), count - 1})[:MAX_LAYOUT_PAGES]


def wrap(model: str, data: dict, images: int = 0) -> dict:
    """Request hệ thống gửi cho model này; ảnh thay bằng một chuỗi giữ chỗ cho gọn."""
    content: list[dict] = [{"type": "text", "text": "<du_lieu>" + json.dumps(data, ensure_ascii=False) + "</du_lieu>"}]
    for _ in range(images):
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,<ảnh trang>"}})
    return {"model": model, "messages": [{"role": "user", "content": content}]}


def run(model: str, file: dict, page: int, original, page_image) -> dict:
    """original: đường dẫn tệp gốc; page_image(n, forms=True): đường dẫn ảnh trang n (150 DPI), forms=False thì bỏ ô chữ
    ký của văn bản ký số."""
    steps: list[dict] = []
    image = Image.open(page_image(page)).convert("RGB")
    result = {"model": model, "page": page, "boxes": [], "image": {"width": image.width, "height": image.height}}
    is_text = file["kind"] == "pdf" and bool(file["has_text"])
    last = file["pages"] - 1

    def timed(name: str, function, *args):
        started = time.time()
        value = function(*args)
        steps.append({"name": name, "seconds": round(time.time() - started, 2)})
        return value

    if model == "trat-ocr":
        lines, text = timed("trat-ocr", provider.ocr_page, image)
        result["output"] = {"pages": [{"no": page + 1, "text": text, "quality": "GOOD" if text.strip() else "BLANK"}]}
        result["request"] = wrap(model, {"pageFrom": page + 1, "language": "vi"}, images=1)
        result["boxes"] = [{"box": line["box"], "label": line["text"], "score": line["score"]} for line in lines if line["text"].strip()]
        result["source"] = "ocr"
    elif model in ("trat-extract", "trat-classify"):
        if is_text:
            pdf = pdf_text.open_pdf(original)
            text = timed("Đọc lớp text", lambda: "\n\n".join(to_lines(pdf_text.pieces(pdf[n])) for n in range(min(len(pdf), MAX_TEXT_PAGES))))
            pdf.close()
        else:
            numbers = sorted({0, last})
            text = "\n\n".join(timed(f"trat-ocr trang {n + 1}", lambda n=n: provider.ocr_page(Image.open(page_image(n)).convert("RGB"))[1]) for n in numbers)
        data = {"text": text} if model == "trat-extract" else {"abstract": "", "text": text}
        handler = provider.extract if model == "trat-extract" else provider.classify
        result["output"] = timed(model, handler, data, [])
        result["request"] = wrap(model, data)
        result["input"] = text
        result["source"] = "text" if is_text else "ocr"
    elif model == "trat-sign-layout":
        numbers = layout_pages(file["pages"], page)
        pages, images = [], []
        pdf = pdf_text.open_pdf(original) if is_text else None
        for n in numbers:
            # hệ thống gọi trat-sign-layout trước khi ký, nên gửi trang chưa có ô chữ ký số, ô số, ô ngày
            full = Image.open(page_image(n, False)).convert("RGB")
            if pdf is not None:
                layout, _ = layout_page(n + 1, pdf_text.pieces(pdf[n]), *full.size)
            else:
                layout = {"page": n + 1, "hasText": False, "lines": []}
            pages.append(layout)
            images.append(host_jpeg(full))
        if pdf is not None:
            pdf.close()
        data = {"fileRole": "MAIN", "pageCount": file["pages"], "signers": [], "pages": pages}
        result["output"] = timed(model, provider.sign_layout, data, images)
        result["line_text"] = {line["id"]: line["text"] for layout in pages for line in layout["lines"]}
        result["request"] = wrap(model, data, images=len(images))
        result["source"] = "text" if is_text else "scan"
        result["pages"] = numbers
    else:
        raise ValueError(f"không có model {model}")
    result["steps"] = steps
    return result
