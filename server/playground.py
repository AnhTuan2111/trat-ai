"""Chạy thử một model trat-* trên tệp người dùng tải lên (trang Chạy thử, issue #9).

Đầu vào dựng như hệ thống quản lý văn bản dựng trước khi gọi /v1, để kết quả trên web giống kết quả khi chạy thật:
    trat-ocr          ảnh của trang đang xem
    trat-extract      PDF có lớp text thì lấy lớp text (tối đa 20 trang); bản scan hay ảnh thì OCR trang đầu và trang
                      cuối trước, vì trích thông tin chỉ cần hai trang đó
    trat-classify     như trat-extract, chữ đó làm phần dự thảo, trích yếu để trống
    trat-sign-layout  tối đa 6 trang (trang 1, trang đang xem, hai trang cuối), mỗi trang kèm ảnh JPEG 100 dpi và các
                      dòng chữ của lớp text theo phần trăm trang; bản scan không có dòng nào, vì hệ thống không OCR trước
                      khi gọi (issue #31)
Kết quả gồm output hệ thống sẽ nhận, request tương ứng (để trang web dựng lệnh curl), thời gian từng bước và các vùng
để tô lên ảnh trang (`regions`, issue #38): mỗi vùng {key, label, page (đếm từ 0), box theo phần trăm trang, score}. key
trùng với dòng kết quả trên web để rê chuột bên này thì vùng bên kia sáng lên. trat-extract, trat-classify không trả vị
trí theo trường, nên vùng của mỗi trường là dòng chữ chứa giá trị đó, dò trên dòng OCR (bản scan) hay dòng lớp text
(PDF có chữ) của trang đầu và trang cuối (`locate`). Chạy thử không ghi vào bảng api_calls, vì đó là số liệu của request
thật.

Với trat-sign-layout, kết quả có thêm `fill`: chỗ ghi số, ngày trên trang đầu (trat/fill.py, issue #52). Trang Chạy thử có
tệp gốc nên đọc được phông, cỡ, màu của từng ký tự trên PDF, kỹ hơn dòng chữ hệ thống gửi; bản scan thì OCR quanh hai ô.
`fill_state` (ô của model, các hàng chữ) được lưu cạnh tệp để kiểm tra và ghi lại sau khi người dùng nhập số, ngày.
"""
import json
import math
import re
import time
import unicodedata
from dataclasses import asdict

from PIL import Image

from trat import fill as filling
from trat import pdf_text
from trat.layout_rules import Piece
from trat.signlayout import host_jpeg
from trat.textlines import to_lines

from . import provider

MAX_TEXT_PAGES = 20
MAX_LAYOUT_PAGES = 6  # hệ thống gửi trat-sign-layout tối đa 6 trang ứng viên


# ---- vùng để tô lên trang (issue #38)

def percent_box(box, width: int, height: int) -> list[float]:
    return [round(box[0] * 100 / width, 2), round(box[1] * 100 / height, 2),
            round(box[2] * 100 / width, 2), round(box[3] * 100 / height, 2)]


def percent_poly(points, width: int, height: int) -> list[list[float]]:
    return [[round(x * 100 / width, 2), round(y * 100 / height, 2)] for x, y in points]


def slanted(points, degrees: float = 1.5) -> bool:
    """Khung bốn góc lệch khỏi hình chữ nhật đứng thẳng: dòng nằm chéo, hay dòng của trang chụp chụm phối cảnh. Cạnh
    trên hay cạnh trái lệch khỏi phương ngang, phương dọc quá chừng ấy độ thì web phải tô theo bốn góc."""
    (x0, y0), (x1, y1), _, (x3, y3) = points[:4]
    top = abs(math.degrees(math.atan2(y1 - y0, x1 - x0)))
    left = abs(math.degrees(math.atan2(x3 - x0, y3 - y0)))
    return min(top, abs(180 - top)) > degrees or min(left, abs(180 - left)) > degrees


def fold(text: str) -> str:
    """Chữ thường, chỉ giữ chữ và số, để so giá trị với dòng chữ bất kể dấu câu, khoảng trắng."""
    return "".join(ch for ch in unicodedata.normalize("NFC", text.lower()) if ch.isalnum())


def locate(key: str, value: str, lines: list[dict]) -> list[dict]:
    """Các dòng chứa giá trị của một trường. lines: {page, text, box (phần trăm)} theo thứ tự đọc.
    Ngày ban hành dạng năm-tháng-ngày thì dò dòng "ngày d tháng m năm y"; "Công văn" lấy dòng "V/v"; độ khẩn, độ mật
    "Thường" là không có dấu nào nên không có vùng. Còn lại: dòng ngắn nhất chứa cả giá trị, không có thì các dòng mà
    mỗi dòng là một đoạn của giá trị (trích yếu, tên cơ quan nằm trên hai dòng) khi chúng phủ từ 60% giá trị trở lên."""
    if not value or (key in ("urgency", "secrecy") and value == "Thường"):
        return []
    date = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", value)
    if date:
        y, m, d = int(date[1]), int(date[2]), int(date[3])
        pattern = re.compile(rf"ngày\D{{0,3}}0?{d}\D{{1,8}}0?{m}\D{{1,8}}{y}|\b0?{d}/0?{m}/{y}\b", re.I)
        return [line for line in lines if pattern.search(line["text"])][:1]
    if key == "docType" and value == "Công văn":
        hits = [line for line in lines if re.match(r"\s*v/v\b", line["text"], re.I)]
        if hits:
            return hits[:1]
    target = fold(value)
    if len(target) < 3:
        return []
    whole = [line for line in lines if target in fold(line["text"])]
    if whole:
        return [min(whole, key=lambda line: len(line["text"]))]
    parts = [line for line in lines if len(fold(line["text"])) >= 4 and fold(line["text"]) in target]
    if parts and sum(len(fold(line["text"])) for line in parts) >= 0.6 * len(target):
        return parts
    return []


def field_regions(output: dict, names: dict[str, str], lines: list[dict]) -> list[dict]:
    regions = []
    for key, label in names.items():
        item = output.get(key)
        if not isinstance(item, dict) or not isinstance(item.get("value"), str):
            continue
        for line in locate(key, item["value"], lines):
            regions.append({"key": key, "label": label, "page": line["page"], "box": line["box"],
                            "score": item.get("confidence")})
    return regions


# tên trường hiện trên web, theo thứ tự trên cột kết quả
EXTRACT_NAMES = {"symbolNumber": "Số ký hiệu", "documentDate": "Ngày ban hành", "docType": "Loại văn bản",
                 "abstractText": "Trích yếu", "signerName": "Người ký", "urgency": "Độ khẩn", "secrecy": "Độ mật",
                 "signerTitle": "Chức vụ người ký", "issuingOrgName": "Cơ quan ban hành",
                 "parentOrgName": "Cơ quan chủ quản"}
CLASSIFY_NAMES = {"docType": "Loại văn bản", "urgency": "Độ khẩn", "secrecy": "Độ mật", "field": "Lĩnh vực"}
ZONE_NAMES = {"SIGN": "Chữ ký", "STAMP": "Con dấu", "NUMBER": "Ô số", "DATE": "Ô ngày", "INITIAL": "Ký nháy",
              "ATTACH_REF": "Kèm theo"}
LAYOUT_NAMES = {"numberLine": "Dòng số", "dateLine": "Dòng ngày", "endMark": "Dấu kết thúc",
                "recipientsLine": "Nơi nhận", "initialLine": "Dòng ký nháy"}


def layout_regions(output: dict, line_boxes: dict[str, tuple[int, list[float]]]) -> list[dict]:
    """Vùng của trat-sign-layout: các vùng đặt chữ ký, con dấu, ô số... (zones, theo phần trăm trang, trang đếm từ 1) và
    các dòng model chỉ ra trên trang có lớp text (dòng số, dòng ngày, dấu kết thúc, nơi nhận, khối chữ ký)."""
    regions = [{"key": f"zone-{i}", "label": ZONE_NAMES.get(zone["kind"], zone["kind"]), "page": zone["page"] - 1,
                "box": zone["box"], "score": zone.get("confidence")} for i, zone in enumerate(output.get("zones") or [])]
    picked = [(key, label, output.get(key)) for key, label in LAYOUT_NAMES.items()]
    for i, block in enumerate(output.get("signBlocks") or []):
        for line in [*block.get("titleLines", []), block.get("nameLine")]:
            picked.append((f"block-{i}", f"Khối chữ ký {i + 1}", line))
    for key, label, line_id in picked:
        if isinstance(line_id, str) and line_id in line_boxes:
            number, box = line_boxes[line_id]
            regions.append({"key": key, "label": label, "page": number, "box": box, "score": None})
    return regions


def rows_of(pieces: list[Piece]) -> list[list[Piece]]:
    """Gom mẩu chữ thành hàng (chồng nhau theo chiều dọc), rồi tách cột khi hai mẩu cách xa nhau, như cách hệ thống
    dựng các dòng gửi cho trat-sign-layout (cùng cách với trat.fill.rows_of)."""
    return filling.rows_of(pieces)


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


def fill_rows(original, page_image, is_text: bool, zones: list[dict]) -> tuple[list, list[dict], bool]:
    """Hàng chữ của trang đầu cho trat.fill: PDF có chữ thì lấy lớp text kèm phông và đường chân chữ từng ký tự; bản scan,
    ảnh thì OCR quanh ô số, ô ngày (provider.scan_rows, trả thêm các ô đã nới theo vết mực). Trả thêm cờ bản scan, để
    khi ghi chỉ xoá vết mực trong ô (trat.fill.erase_boxes)."""
    image = Image.open(page_image(0, False)).convert("RGB")
    if str(original).lower().endswith(".pdf"):
        # mẫu biểu không có Quốc hiệu thì tệp bị coi là không có chữ (is_text), nhưng lớp text vẫn đọc được
        pdf = pdf_text.open_pdf(original)
        page = pdf[0]
        if is_text or filling.has_text_layer(page):
            rows = filling.text_rows(pdf_text.pieces(page), *image.size, filling.char_fonts(page, *image.size))
            pdf.close()
            return rows, zones, False
        pdf.close()
    return *provider.scan_rows(image, zones, 1), True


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
        kept = [line for line in lines if line["text"].strip()]
        result["boxes"] = [{"box": line["box"], "label": line["text"], "score": line["score"]} for line in kept]
        result["regions"] = [{"key": f"line-{i}", "label": f"Dòng {i + 1}", "page": page, "score": line["score"],
                              "box": percent_box(line["box"], image.width, image.height),
                              # dòng chéo, dòng dọc, dòng của trang chụp nghiêng thì gửi thêm bốn góc để web tô
                              # theo hướng chữ
                              **({"poly": percent_poly(line["poly"], image.width, image.height)}
                                 if line.get("poly") and (line.get("tilted") or slanted(line["poly"])) else {})}
                             for i, line in enumerate(kept)]
        result["source"] = "ocr"
    elif model in ("trat-extract", "trat-classify"):
        # dòng chữ của trang đầu và trang cuối, theo phần trăm trang, để dò vị trí từng trường
        found: list[dict] = []
        if is_text:
            pdf = pdf_text.open_pdf(original)
            text = timed("Đọc lớp text", lambda: "\n\n".join(to_lines(pdf_text.pieces(pdf[n])) for n in range(min(len(pdf), MAX_TEXT_PAGES))))
            for n in sorted({0, last}):
                width, height = Image.open(page_image(n)).size
                for row in rows_of(pdf_text.pieces(pdf[n])):
                    box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row), max(q.box[3] for q in row)]
                    found.append({"page": n, "text": " ".join(q.text for q in row), "box": percent_box(box, width, height)})
            pdf.close()
        else:
            parts = []
            for n in sorted({0, last}):
                scan = Image.open(page_image(n)).convert("RGB")
                lines, page_text = timed(f"trat-ocr trang {n + 1}", provider.ocr_page, scan)
                parts.append(page_text)
                found += [{"page": n, "text": line["text"], "box": percent_box(line["box"], scan.width, scan.height)}
                          for line in lines if line["text"].strip()]
            text = "\n\n".join(parts)
        data = {"text": text} if model == "trat-extract" else {"abstract": "", "text": text}
        handler = provider.extract if model == "trat-extract" else provider.classify
        result["output"] = timed(model, handler, data, [])
        result["regions"] = field_regions(result["output"], EXTRACT_NAMES if model == "trat-extract" else CLASSIFY_NAMES, found)
        result["request"] = wrap(model, data)
        result["input"] = text
        result["source"] = "text" if is_text else "ocr"
    elif model == "trat-sign-layout":
        numbers = layout_pages(file["pages"], page)
        pages, images = [], []
        line_boxes: dict[str, tuple[int, list[float]]] = {}
        pdf = pdf_text.open_pdf(original) if is_text else None
        for n in numbers:
            # hệ thống gọi trat-sign-layout trước khi ký, nên gửi trang chưa có ô chữ ký số, ô số, ô ngày
            full = Image.open(page_image(n, False)).convert("RGB")
            if pdf is not None:
                layout, boxes = layout_page(n + 1, pdf_text.pieces(pdf[n]), *full.size)
                line_boxes.update({k: (number - 1, percent_box(box, *full.size)) for k, (number, box) in boxes.items()})
            else:
                layout = {"page": n + 1, "hasText": False, "lines": []}
            pages.append(layout)
            images.append(host_jpeg(full))
        if pdf is not None:
            pdf.close()
        data = {"fileRole": "MAIN", "pageCount": file["pages"], "signers": [], "pages": pages}
        result["output"] = timed(model, provider.sign_layout, data, images)
        zones = (result["output"].get("zones") or []) + (result["output"].get("fill") or {}).get("zones", [])
        rows, zones, scan = timed("Đọc chỗ ghi số, ngày", fill_rows, original, page_image, is_text, zones)
        fill = filling.analyze(zones, rows, 1, {}, Image.open(page_image(0, False)).convert("RGB") if scan else None)
        fill.pop("rows")
        result["fill"] = fill
        result["fill_state"] = {"zones": zones, "rows": [asdict(row) for row in rows], "scan": scan}
        result["line_text"] = {line["id"]: line["text"] for layout in pages for line in layout["lines"]}
        result["regions"] = layout_regions(result["output"], line_boxes)
        result["request"] = wrap(model, data, images=len(images))
        result["source"] = "text" if is_text else "scan"
        result["pages"] = numbers
    else:
        raise ValueError(f"không có model {model}")
    result["steps"] = steps
    return result
