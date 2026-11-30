"""Chạy thử một model trat-* trên tệp người dùng tải lên (trang Chạy thử, issue #9).

Đầu vào dựng như hệ thống quản lý văn bản dựng trước khi gọi /v1, để kết quả trên web giống kết quả khi chạy thật:
    trat-ocr          ảnh của trang đang xem
    trat-extract      PDF có lớp text thì lấy lớp text (tối đa 20 trang); bản scan hay ảnh thì OCR trang đầu và trang
                      cuối trước, vì trích thông tin chỉ cần hai trang đó
    trat-classify     như trat-extract, chữ đó làm phần dự thảo, trích yếu để trống
    trat-sign-layout  các dòng chữ của trang đầu và trang cuối kèm toạ độ theo phần trăm trang, lấy từ lớp text hay OCR
Kết quả gồm output hệ thống sẽ nhận, request tương ứng (để trang web dựng lệnh curl), thời gian từng bước và các khung
để vẽ lên ảnh trang. Chạy thử không ghi vào bảng api_calls, vì đó là số liệu của request thật.
"""
import json
import time

from PIL import Image

from trat import pdf_text
from trat.layout_rules import Piece
from trat.textlines import to_lines

from . import provider

MAX_TEXT_PAGES = 20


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
        line_id = f"p{number}l{k}"
        boxes[line_id] = (number, box)
        lines.append({"id": line_id, "text": text, "size": 13, "upper": text.isupper(),
                      "box": [round(box[0] * 100 / width, 1), round(box[1] * 100 / height, 1),
                              round(box[2] * 100 / width, 1), round(box[3] * 100 / height, 1)]})
    return {"no": number, "hasText": True, "lines": lines}, boxes


def wrap(model: str, data: dict, with_image: bool = False) -> dict:
    """Request hệ thống gửi cho model này; ảnh thay bằng một chuỗi giữ chỗ cho gọn."""
    content: list[dict] = [{"type": "text", "text": "<du_lieu>" + json.dumps(data, ensure_ascii=False) + "</du_lieu>"}]
    if with_image:
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,<ảnh trang>"}})
    return {"model": model, "messages": [{"role": "user", "content": content}]}


def run(model: str, file: dict, page: int, original, page_image) -> dict:
    """original: đường dẫn tệp gốc; page_image(n): đường dẫn ảnh trang n (150 DPI, vẽ kèm ô chữ ký)."""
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
        result["request"] = wrap(model, {"pageFrom": page + 1, "language": "vi"}, with_image=True)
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
        pages, boxes = [], {}
        for n in sorted({0, last}):
            size = Image.open(page_image(n)).size
            if is_text:
                pdf = pdf_text.open_pdf(original)
                pieces = pdf_text.pieces(pdf[n])
                pdf.close()
            else:
                lines, _ = timed(f"trat-ocr trang {n + 1}", provider.ocr_page, Image.open(page_image(n)).convert("RGB"))
                pieces = [Piece(line["text"], tuple(line["box"]), tilted=line.get("tilted", False)) for line in lines]
            layout, found = layout_page(n + 1, pieces, *size)
            pages.append(layout)
            boxes.update(found)
        data = {"fileRole": "MAIN", "pageCount": file["pages"], "signers": [], "pages": pages}
        output = timed(model, provider.sign_layout, data, [])
        result["output"] = output
        result["line_text"] = {line["id"]: line["text"] for layout in pages for line in layout["lines"]}
        result["request"] = wrap(model, data)
        result["source"] = "text" if is_text else "ocr"
        marks = [("numberLine", "Dòng số"), ("dateLine", "Dòng ngày"), ("endMark", "Dấu kết thúc"), ("recipientsLine", "Nơi nhận")]
        found = [(output.get(key), label) for key, label in marks]
        for block in output.get("signBlocks", []):
            found += [(line_id, "Chức vụ người ký") for line_id in block["titleLines"]] + [(block["nameLine"], "Họ tên người ký")]
        for line_id, label in found:
            if line_id in boxes and boxes[line_id][0] == page + 1:
                result["boxes"].append({"box": [round(v) for v in boxes[line_id][1]], "label": label})
    else:
        raise ValueError(f"không có model {model}")
    result["steps"] = steps
    return result
