"""Chạy thử một model trat-* ở trang Chạy thử (issue #9). server/trials.py gọi tệp này trên luồng nền và lưu kết quả thành một lần chạy.

Model đọc tệp thì đầu vào dựng như hệ thống quản lý văn bản dựng trước khi gọi /v1, để kết quả trên web giống kết quả khi chạy thật:
    trat-ocr          ảnh từng trang, bắt đầu từ trang đang xem, tối đa MAX_TEXT_PAGES trang
    trat-extract      PDF có lớp text thì lấy lớp text (tối đa 20 trang); bản scan hay ảnh thì OCR trang đầu và trang
                      cuối trước, vì trích thông tin chỉ cần hai trang đó
    trat-summary      chữ của cả văn bản, kèm số ký hiệu, ngày, cơ quan, trích yếu do trat-extract đọc, vì câu mở dựng từ các trường ấy
    trat-form         chữ của cả văn bản và khuôn các trường người thử chọn
    trat-sign-layout  các trang người thử chọn (mặc định trang 1, trang đang xem, hai trang cuối), mỗi trang kèm ảnh JPEG 100 dpi và các
                      dòng chữ của lớp text theo phần trăm trang; bản scan không có dòng nào, vì hệ thống không OCR trước
                      khi gọi (issue #31)
Trang nào trat-ocr đã đọc bằng bản đang chạy thì các model khác dùng lại chữ ấy, không đọc lần nữa (`page_lines`).

Các model còn lại nhận dữ liệu người thử nhập (`run_data`): trích yếu, câu hỏi, danh sách ứng viên...

Kết quả gồm output hệ thống sẽ nhận, request tương ứng (`request` là thân request, `data` là phần giữa thẻ <du_lieu>), thời gian từng bước
và các vùng để tô lên ảnh trang (`regions`, issue #38): mỗi vùng {key, label, page (đếm từ 0), box theo phần trăm trang, score}. key
trùng với dòng kết quả trên web để rê chuột bên này thì vùng bên kia sáng lên. Model không trả vị trí của giá trị, nên vùng của mỗi trường
là dòng chữ chứa giá trị đó, dò trên dòng OCR (bản scan) hay dòng lớp text (PDF có chữ) (`locate`). Chạy thử không ghi vào bảng
api_calls, vì đó là số liệu của request thật.

Với trat-sign-layout, kết quả có thêm `fill`: chỗ ghi số, ngày trên trang đầu (trat/fill.py, issue #52). Trang Chạy thử có
tệp gốc nên đọc được phông, cỡ, màu của từng ký tự trên PDF, kỹ hơn dòng chữ hệ thống gửi; bản scan thì OCR quanh hai ô.
`fill_state` (ô của model, các hàng chữ) lưu cùng lần chạy để kiểm tra và ghi lại sau khi người dùng nhập số, ngày.
"""
import json
import math
import re
import threading
import time
import unicodedata
from dataclasses import asdict
from datetime import date
from pathlib import Path

from PIL import Image

from trat import fill as filling
from trat import pdf_text
from trat.layout_rules import Piece
from trat.signlayout import host_jpeg
from trat.textlines import to_lines

from . import provider, releases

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


class Stopped(Exception):
    """Người thử bấm Dừng."""


class Progress:
    """Tiến độ của một lần chạy: các bước đã xong, bước đang làm, kết quả tạm. Luồng nền ghi, API đọc."""

    def __init__(self):
        self.steps: list[dict] = []
        self.now: dict | None = None
        self.partial: dict | None = None
        self.stop = threading.Event()

    def run(self, name: str, function, *args):
        if self.stop.is_set():
            raise Stopped()
        started = time.time()
        self.now = {"name": name, "since": started}
        value = function(*args)
        self.steps.append({"name": name, "seconds": round(time.time() - started, 2)})
        self.now = None
        return value


def wrap(model: str, data: dict | None, images: int = 0) -> dict:
    """Thân request hệ thống gửi cho model này. Phần dữ liệu để riêng ở `data` của kết quả, ảnh thay bằng một chuỗi giữ chỗ cho gọn."""
    tag = "<du_lieu>…</du_lieu>"
    if not images:
        return {"model": model, "messages": [{"role": "user", "content": tag}]}
    content: list[dict] = [{"type": "text", "text": tag}] if data is not None else []
    content += [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64,<ảnh trang>"}} for _ in range(images)]
    return {"model": model, "messages": [{"role": "user", "content": content}]}


# ---- chữ của tệp

def ocr_version() -> str:
    return (releases.active("trat-ocr") or {}).get("version") or "local"


def _saved(folder: Path, page: int) -> Path:
    return folder / f"ocr-{page}-{ocr_version()}.json"


def read_page(folder: Path, page: int, image_path: Path) -> dict:
    """OCR một trang rồi cất lại cạnh tệp: {lines: [{text, score, box, poly?}] theo phần trăm trang, text}."""
    image = Image.open(image_path).convert("RGB")
    lines, text = provider.read_page(image)
    out = {"text": text, "at": time.time(), "lines": [
        {"text": line["text"], "score": line["score"], "box": percent_box(line["box"], image.width, image.height),
         # dòng chéo, dòng dọc, dòng của trang chụp nghiêng thì gửi thêm bốn góc để web tô theo hướng chữ
         **({"poly": percent_poly(line["poly"], image.width, image.height)}
            if line.get("poly") and (line.get("tilted") or slanted(line["poly"])) else {})}
        for line in lines if line["text"].strip()]}
    _saved(folder, page).write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
    return out


def page_lines(progress: Progress, folder: Path, page: int, image_path: Path) -> dict:
    """Chữ của một trang quét: đã đọc bằng bản trat-ocr đang chạy thì lấy lại, chưa thì đọc."""
    path = _saved(folder, page)
    if path.exists():
        return progress.run(f"Dùng lại chữ trang {page + 1}", lambda: json.loads(path.read_text(encoding="utf-8")))
    return progress.run(f"Đọc chữ trang {page + 1}", read_page, folder, page, image_path)


def file_text(progress: Progress, file: dict, original: Path, page_image, pages: list[int]) -> tuple[str, list[dict], str]:
    """(chữ, các dòng kèm vị trí, nguồn text hay ocr) của các trang đã chọn."""
    found: list[dict] = []
    if file["kind"] == "pdf" and file["has_text"]:
        def read() -> str:
            pdf = pdf_text.open_pdf(original)
            texts = []
            for n in pages:
                pieces = pdf_text.pieces(pdf[n])
                texts.append(to_lines(pieces))
                width, height = Image.open(page_image(n)).size
                for row in rows_of(pieces):
                    box = [min(q.box[0] for q in row), min(q.box[1] for q in row), max(q.box[2] for q in row), max(q.box[3] for q in row)]
                    found.append({"page": n, "text": " ".join(q.text for q in row), "box": percent_box(box, width, height)})
            pdf.close()
            return "\n\n".join(texts)
        return progress.run("Đọc lớp chữ", read), found, "text"
    texts = []
    for n in pages:
        got = page_lines(progress, original.parent, n, page_image(n))
        texts.append(got["text"])
        found += [{"page": n, "text": line["text"], "box": line["box"]} for line in got["lines"]]
    return "\n\n".join(texts), found, "ocr"


# ---- vị trí của một giá trị trong văn bản

def span_box(line: dict, start: int, end: int) -> list[float]:
    """Khung của đoạn ký tự start..end trong dòng, chia theo số ký tự: chữ không đều bề rộng nên lệch vài phần trăm, đủ để tô."""
    x0, y0, x1, y1 = line["box"]
    size = max(len(line["text"]), 1)
    pad = (x1 - x0) / size * 0.4
    return [round(max(x0, x0 + (x1 - x0) * start / size - pad), 2), y0, round(min(x1, x0 + (x1 - x0) * end / size + pad), 2), y1]


DATE_WORDS = r"(?:ngày\s*)?0?{d}\s*(?:tháng|/|-|\.)\s*0?{m}\s*(?:năm|/|-|\.)\s*{y}"


def find_value(value, lines: list[dict], first: bool = False) -> list[dict]:
    """Chỗ ghi một giá trị: [{page, box}]. Ngày dạng năm-tháng-ngày thì dò mọi cách viết ngày, kể cả khi ngày bị ngắt sang dòng dưới.
    Giá trị có ở nhiều dòng thì lấy dòng ngắn nhất, vì dòng ấy thường chỉ ghi mỗi giá trị; first=True thì lấy dòng đứng trước."""
    text = str(value or "").strip()
    if len(text) < 2:
        return []
    iso = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", text)
    if iso:
        pattern = re.compile(DATE_WORDS.format(y=int(iso[1]), m=int(iso[2]), d=int(iso[3])), re.I)
        for i, line in enumerate(lines):
            hit = pattern.search(line["text"])
            if hit:
                return [{"page": line["page"], "box": span_box(line, *hit.span())}]
            after = lines[i + 1] if i + 1 < len(lines) and lines[i + 1]["page"] == line["page"] else None
            if after:
                joined = line["text"] + " " + after["text"]
                hit = pattern.search(joined)
                if hit and hit.start() < len(line["text"]) < hit.end():
                    cut = hit.end() - len(line["text"]) - 1
                    return [{"page": line["page"], "box": span_box(line, hit.start(), len(line["text"]))}, {"page": line["page"], "box": span_box(after, 0, cut)}]
        return []
    low = text.lower()
    hits = [(line, line["text"].lower().find(low)) for line in lines]
    hits = [(line, at) for line, at in hits if at >= 0]
    if hits:
        line, at = hits[0] if first else min(hits, key=lambda hit: len(hit[0]["text"]))
        return [{"page": line["page"], "box": span_box(line, at, at + len(text))}]
    return [{"page": line["page"], "box": line["box"]} for line in locate("", text, lines)]


# ---- từng model đọc tệp

def _ocr(file, page, original, page_image, progress, options) -> dict:
    order = [page, *(n for n in range(file["pages"]) if n != page)][:MAX_TEXT_PAGES]
    pages: list[dict] = []
    result = {"pages": pages, "source": "ocr"}
    progress.partial = result

    def shape() -> dict:
        done = sorted(pages, key=lambda p: p["page"])
        result["output"] = {"pages": [{"no": p["page"] + 1, "text": p["text"], "quality": "GOOD" if p["text"].strip() else "BLANK"} for p in done]}
        result["regions"] = [{"key": f"line-{p['page']}-{i}", "label": f"Dòng {i + 1}", "page": p["page"], "box": line["box"], "score": line["score"],
                              **({"poly": line["poly"]} if line.get("poly") else {})} for p in done for i, line in enumerate(p["lines"])]
        result["request"] = wrap("trat-ocr", {}, images=len(done))
        result["data"] = {}
        return result
    try:
        for n in order:
            got = progress.run(f"Đọc chữ trang {n + 1}", read_page, original.parent, n, page_image(n))
            pages.append({"page": n, "text": got["text"], "lines": got["lines"], "seconds": progress.steps[-1]["seconds"]})
            shape()
    except Stopped:
        if not pages:
            raise
        result["stopped"] = True
    return shape()


def _extract(file, page, original, page_image, progress, options) -> dict:
    count = file["pages"]
    pages = list(range(min(count, MAX_TEXT_PAGES))) if file["has_text"] else sorted({0, count - 1})
    text, found, source = file_text(progress, file, original, page_image, pages)
    data = {"text": text}
    output = progress.run("Trích thông tin", provider.run_task, "trat-extract", data)
    # trường tìm ở trang đầu và trang cuối trước, vì số ký hiệu, người ký nằm ở đó
    ends = [line for line in found if line["page"] in (0, count - 1)]
    return {"output": output, "regions": field_regions(output, EXTRACT_NAMES, ends or found), "request": wrap("trat-extract", data), "data": data, "source": source}


def value_of(output: dict, key: str) -> str | None:
    return (output.get(key) or {}).get("value")


def _summary(file, page, original, page_image, progress, options) -> dict:
    text, found, source = file_text(progress, file, original, page_image, list(range(min(file["pages"], MAX_TEXT_PAGES))))
    head = progress.run("Đọc số, ngày, trích yếu", provider.run_task, "trat-extract", {"text": text})
    data = {"docType": value_of(head, "docType"), "symbolNumber": value_of(head, "symbolNumber"), "documentDate": value_of(head, "documentDate"),
            "issuingOrg": value_of(head, "issuingOrgName"), "abstract": value_of(head, "abstractText"), "text": text}
    output = progress.run("Tóm tắt", provider.run_task, "trat-summary", data)
    regions = []
    for i, action in enumerate(output.get("actions") or []):
        if action.get("deadline"):
            day = "/".join(reversed(action["deadline"].split("-")))
            regions += [{"key": f"action-{i}", "label": f"Hạn {day}", "score": None, **spot} for spot in find_value(action["deadline"], found)]
    return {"output": output, "regions": regions, "request": wrap("trat-summary", data), "data": data, "source": source}


JSON_TYPES = {"text": {"type": ["string", "null"]}, "date": {"type": ["string", "null"]}, "number": {"type": ["number", "null"]}}


def form_schema(template: dict) -> dict:
    """JSON schema của một khuôn: trường của nhóm không có key nằm ở gốc, nhóm có key là một danh sách object."""
    properties: dict = {}
    for group in template["groups"]:
        fields = {f["key"]: JSON_TYPES.get(f.get("type"), JSON_TYPES["text"]) for f in group["fields"] if f.get("key")}
        if group.get("key"):
            properties[group["key"]] = {"type": "array", "items": {"type": "object", "properties": fields, "required": list(fields)}}
        else:
            properties.update(fields)
    return {"type": "object", "properties": properties, "required": list(properties)}


def form_request(template: dict, text: str) -> dict:
    notes = [f"- {f['key']}: {f['name']}{'. ' + f['note'] if f.get('note') else ''}" for group in template["groups"] for f in group["fields"] if f.get("key")]
    ask = (f"Đọc {template['name'].lower()} dưới đây và điền các trường theo khuôn JSON. Ngày viết dạng yyyy-MM-dd. Biểu mẫu không ghi thì để null.\n"
           + "\n".join(notes) + f"\n\n<du_lieu>\n{text}\n</du_lieu>")
    return {"model": "trat-form", "messages": [{"role": "user", "content": ask}], "temperature": 0,
            # Gemma suy nghĩ trước khi điền thì đúng hơn chừng 2% trường nhưng chờ lâu gấp ba (đo trên tờ khai, xem server/llm.py)
            "chat_template_kwargs": {"enable_thinking": False},
            "response_format": {"type": "json_schema", "json_schema": {"name": "form", "schema": form_schema(template)}}}


def _form(file, page, original, page_image, progress, options) -> dict:
    template = options.get("template")
    if not template or not any(group["fields"] for group in template.get("groups", [])):
        raise ValueError("chọn khuôn có ít nhất một trường")
    text, found, source = file_text(progress, file, original, page_image, list(range(min(file["pages"], MAX_TEXT_PAGES))))
    request = form_request(template, text)
    message, _, _ = progress.run("Điền từng trường", provider.run_chat, "trat-form", request)
    output = json.loads(message.get("content") or "{}")
    regions = []

    def tint(key: str, label: str, value, lines: list[dict], first: bool = False) -> int:
        spots = find_value(value, lines, first)
        regions.extend({"key": key, "label": label, "score": None, **spot} for spot in spots)
        return next((i for i, line in enumerate(found) if spots and line["page"] == spots[0]["page"] and line["box"][1] == spots[0]["box"][1]), -1)
    for group in template["groups"]:
        if not group.get("key"):
            for f in group["fields"]:
                tint(f["key"], f["name"], output.get(f["key"]), found)
            continue
        # các người, các mục trong danh sách đứng lần lượt trên giấy: mục sau tìm từ chỗ trường đầu của nó trở đi, để hai người cùng
        # chức vụ không trỏ chung một chỗ, và người đứng tên ký ở cuối đơn không kéo tên mình trong danh sách xuống đó
        start = 0
        for i, item in enumerate(output.get(group["key"]) or []):
            for k, f in enumerate(group["fields"]):
                at = tint(f"{group['key']}.{i}.{f['key']}", f["name"], (item or {}).get(f["key"]), found[start:], True)
                if k == 0 and at >= 0:
                    start = at
    return {"output": output, "regions": regions, "request": request, "data": None, "template": template, "source": source}


def _sign_layout(file, page, original, page_image, progress, options) -> dict:
    is_text = file["kind"] == "pdf" and bool(file["has_text"])
    wanted = [n for n in options.get("pages") or [] if isinstance(n, int) and 0 <= n < file["pages"]]
    numbers = sorted(set(wanted))[:MAX_LAYOUT_PAGES] or layout_pages(file["pages"], page)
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
    output = progress.run("Tìm chỗ ký, đóng dấu", provider.run_task, "trat-sign-layout", data, images)
    result = {"output": output, "request": wrap("trat-sign-layout", data, images=len(images)), "data": data, "source": "text" if is_text else "scan",
              "sent": numbers, "line_text": {line["id"]: line["text"] for layout in pages for line in layout["lines"]},
              "regions": layout_regions(output, line_boxes)}
    if 0 in numbers:
        zones = (output.get("zones") or []) + (output.get("fill") or {}).get("zones", [])
        rows, zones, scan = progress.run("Đọc chỗ ghi số, ngày", fill_rows, original, page_image, is_text, zones)
        fill = filling.analyze(zones, rows, 1, {}, Image.open(page_image(0, False)).convert("RGB") if scan else None)
        fill.pop("rows")
        result["fill"] = fill
        result["fill_state"] = {"zones": zones, "rows": [asdict(row) for row in rows], "scan": scan}
    return result


FILE_MODELS = {"trat-ocr": _ocr, "trat-extract": _extract, "trat-summary": _summary, "trat-form": _form, "trat-sign-layout": _sign_layout}


def run_file(model: str, file: dict, page: int, original: Path, page_image, progress: Progress, options: dict) -> dict:
    """original: đường dẫn tệp gốc; page_image(n, forms=True): đường dẫn ảnh trang n (150 DPI), forms=False thì bỏ ô chữ
    ký của văn bản ký số."""
    result = FILE_MODELS[model](file, page, original, page_image, progress, options)
    return {"model": model, "page": page, "steps": progress.steps, **result}


# ---- từng model nhận dữ liệu

def _classify(data, progress, options, draft_text) -> dict:
    """Có dự thảo thì chạy hai lượt, chỉ trích yếu và cả dự thảo, để người thử thấy dự thảo làm kết quả đổi ra sao."""
    alone = {"abstract": data.get("abstract") or "", "text": "", "catalogs": options.get("catalogs") or {}}
    if not draft_text:
        return {"output": progress.run("Phân loại", provider.run_task, "trat-classify", alone), "data": alone}
    both = {**alone, "text": draft_text}
    result = {"data": both, "output": progress.run("Phân loại, có dự thảo", provider.run_task, "trat-classify", both)}
    if alone["abstract"].strip():
        result["alone"] = progress.run("Phân loại, chỉ trích yếu", provider.run_task, "trat-classify", alone)
    return result


def _search(data, progress, options) -> dict:
    """Mỗi câu hỏi một kết quả, kèm cụm từ nào thành bộ lọc nào."""
    from trat.search import parse
    today = data.get("today") or date.today().isoformat()
    criteria = options.get("criteria") or []
    items = []
    for q in data.get("questions") or [data.get("q") or ""]:
        started = time.time()
        parts: list[dict] = []
        plain = " ".join(q.split())
        output = parse(q, date.fromisoformat(today), criteria, parts)
        at = plain.lower().find((output["keywords"] or "\0").lower())
        if at >= 0:
            parts.append({"key": "keywords", "start": at, "end": at + len(output["keywords"])})
        items.append({"q": plain, "output": output, "parts": sorted(parts, key=lambda p: p["start"]), "ms": round((time.time() - started) * 1000, 1)})
    sent = {"q": items[0]["q"], "today": today, "criteria": criteria}
    return {"output": items[0]["output"], "items": items, "data": sent}


def run_data(model: str, data: dict, progress: Progress, options: dict, draft_text: str = "") -> dict:
    if model == "trat-chat":
        body = {"model": model, "messages": data["messages"], "tools": data.get("tools") or None, "temperature": 0,
                # để Gemma suy nghĩ thì có lúc nó nghĩ hết lượt chữ mà chưa trả lời câu nào
                "chat_template_kwargs": {"enable_thinking": False}}
        body = {k: v for k, v in body.items() if v is not None}
        message, finish, _ = progress.run("Trát trả lời", provider.run_chat, model, body)
        result = {"output": {"choices": [{"message": message, "finish_reason": finish}]}, "message": message, "finish": finish, "request": body, "data": None}
    elif model == "trat-classify":
        result = _classify(data, progress, options, draft_text)
    elif model == "trat-search":
        result = progress.run("Hiểu câu hỏi", _search, data, Progress(), options)
    else:
        result = {"data": data, "output": progress.run("Trát chạy", provider.run_task, model, data)}
        if model == "trat-draft" and options.get("blank") and (data.get("purpose") or "").strip():
            result["blank"] = progress.run("Viết khi bỏ trống ý", provider.run_task, model, {**data, "purpose": ""})
    return {"model": model, "steps": progress.steps, "request": wrap(model, result.get("data")), "source": "data", **result}
