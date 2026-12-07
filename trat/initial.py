"""Đoán chỗ ký nháy theo dòng chữ của lớp text (issue #30).

Ký nháy là chữ ký tắt của người soạn hay người duyệt nội dung, nhỏ chừng 8-15 mm, và gần như luôn đặt ngay cuối một dòng chữ:
sau dấu "./." cuối thân bài, cuối dòng chức vụ, cuối dòng "Lưu", cuối trang. Model nhìn ảnh (trat.signnet) khó thấy khung nhỏ
cỡ đó, nên ở đây mỗi dòng của lớp text là một ứng viên: line_features dựng đặc trưng cho từng dòng, một bộ phân loại (train ở
scripts.train_initial) chấm dòng nào mang ký nháy, rồi place đặt khung ở cuối dòng đó.

lines là danh sách {"text", "box"} như scripts.sign_labels.page_lines ghi, khung pixel ở 150 dpi.
"""
import re

from trat.docmodel import fold
from trat.signzone import MM

FEATURES = (
    "y0", "y1", "x0", "x1", "width", "height_mm", "chars", "upper", "digits",
    "end_mark", "end_dot", "end_semicolon", "end_colon", "end_comma",
    "luu", "dash", "recipients", "title", "rank_bottom", "rank_bottom_share",
    "gap_below_mm", "gap_above_mm", "free_right_mm", "next_recipients", "next_title", "next_dash",
    "body_end", "above_recipients", "last_mark", "page_share", "first_page", "last_page", "pages", "lines",
    "has_recipients", "has_mark", "has_title", "has_luu", "title_first", "prev_mark", "recipients_mm",
    "issuer", "kind",
)
ISSUER = FEATURES.index("issuer")
KIND = FEATURES.index("kind")
TITLE = re.compile(r"^(kt|tm|tl|q|tuq)\s*\.")


def squash(text: str) -> str:
    """Bỏ mọi khoảng trắng: lớp text hay tách dấu kết thúc thành "./ ."."""
    return re.sub(r"\s+", "", text)


def titleish(text: str) -> bool:
    """Dòng chức vụ in hoa ngắn ("KT. BỘ TRƯỞNG", "THỨ TRƯỞNG", "CHỦ TỊCH") hay tên cơ quan in hoa."""
    letters = [c for c in text if c.isalpha()]
    if TITLE.match(fold(text).strip()):
        return True
    return len(letters) >= 3 and len(text) <= 45 and sum(c.isupper() for c in letters) / len(letters) > 0.7


def clean(lines: list[dict]) -> list[dict]:
    """Dòng có chữ, xếp từ trên xuống, trái sang phải."""
    return sorted((l for l in lines if l["text"].strip()), key=lambda l: (round(l["box"][1]), l["box"][0]))


def line_features(lines: list[dict], width: float, height: float, page: int, pages: int, issuer: int,
                  kind: int = 0) -> list[list[float]]:
    """Một hàng đặc trưng cho mỗi dòng của clean(lines), theo thứ tự FEATURES. issuer, kind: mã cơ quan ban hành và mã loại
    văn bản (0 là không rõ)."""
    lines = clean(lines)
    n = len(lines)
    folded = [fold(l["text"]).strip() for l in lines]
    squashed = [squash(l["text"]) for l in lines]
    titles = [titleish(l["text"]) for l in lines]
    recipients = [l["box"][1] for l, f in zip(lines, folded) if f.startswith("noi nhan")]
    limit = min(recipients) if recipients else None
    above = [i for i, l in enumerate(lines) if limit is not None and l["box"][3] <= limit + 1]
    body_end = max(above, key=lambda i: lines[i]["box"][3]) if above else None
    marks = [i for i, s in enumerate(squashed) if s.endswith("./.")]
    last_mark = max(marks, key=lambda i: lines[i]["box"][3]) if marks else None
    bottoms = sorted(range(n), key=lambda i: -lines[i]["box"][3])
    rank = {i: r for r, i in enumerate(bottoms)}
    page_flags = [float(bool(recipients)), float(bool(marks)), float(any(titles)),
                  float(any(f.startswith("luu") for f in folded))]
    rows = []
    for i, line in enumerate(lines):
        x0, y0, x1, y1 = line["box"]
        text = line["text"]
        letters = [c for c in text if c.isalpha()]
        below = [j for j in range(n) if lines[j]["box"][1] >= y1 - 1 and j != i]
        upper = [j for j in range(n) if lines[j]["box"][3] <= y0 + 1 and j != i]
        nearest = min(below, key=lambda j: lines[j]["box"][1]) if below else None
        gap_below = (lines[nearest]["box"][1] - y1) / MM if nearest is not None else (height - y1) / MM
        gap_above = (y0 - max(lines[j]["box"][3] for j in upper)) / MM if upper else y0 / MM
        # chỗ trống bên phải dòng: tới mẩu chữ kế bên cùng hàng, không có thì tới mép trang
        same_row = [lines[j]["box"][0] for j in range(n)
                    if j != i and lines[j]["box"][0] > x1 and lines[j]["box"][1] < y1 and lines[j]["box"][3] > y0]
        free_right = ((min(same_row) if same_row else width) - x1) / MM
        s = squashed[i]
        previous = max(upper, key=lambda j: lines[j]["box"][3]) if upper else None
        rows.append([
            y0 / height, y1 / height, x0 / width, x1 / width, (x1 - x0) / width, (y1 - y0) / MM, len(text),
            sum(c.isupper() for c in letters) / max(len(letters), 1), sum(c.isdigit() for c in text) / max(len(text), 1),
            float(s.endswith("./.")), float(s.endswith(".")), float(s.endswith(";")), float(s.endswith(":")),
            float(s.endswith(",")),
            float(folded[i].startswith("luu")), float(text.lstrip().startswith("-")), float(folded[i].startswith("noi nhan")),
            float(titles[i]), rank[i], rank[i] / max(n, 1),
            gap_below, gap_above, free_right,
            float(nearest is not None and folded[nearest].startswith("noi nhan")),
            float(nearest is not None and titles[nearest]),
            float(nearest is not None and lines[nearest]["text"].lstrip().startswith("-")),
            float(i == body_end), float(limit is not None and y1 <= limit + 1), float(i == last_mark),
            page / max(pages, 1), float(page == 1), float(page == pages), pages, n,
            *page_flags,
            float(titles[i] and (previous is None or not titles[previous])),
            float(previous is not None and squashed[previous].endswith("./.")),
            (y0 - limit) / MM if limit is not None else 999.0,
            issuer, kind,
        ])
    return rows


def match(lines: list[dict], box: list[float]) -> int | None:
    """Chỉ số (trong clean(lines)) của dòng mang ký nháy box: tâm khung trong khoảng cao của dòng nới 6 mm, và từ 5 mm
    trước tới 40 mm sau đầu bên phải của dòng; nhiều dòng thì lấy dòng gần nhất. None khi ký nháy không bám dòng nào."""
    lines = clean(lines)
    cx, cy = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    best = None
    for i, line in enumerate(lines):
        x0, y0, x1, y1 = line["box"]
        if y0 - 6 * MM <= cy <= y1 + 6 * MM and x1 - 5 * MM <= cx <= x1 + 40 * MM:
            cost = abs(cy - (y0 + y1) / 2) + 0.3 * abs(cx - x1)
            if best is None or cost < best[0]:
                best = (cost, i)
    return best[1] if best else None


def place(line: dict, shape: dict, width: float) -> list[float]:
    """Khung ký nháy cho một dòng: tâm lệch shape["dx"], shape["dy"] (pixel) so với đầu phải và giữa dòng, cỡ shape["w"] x
    shape["h"]; không cho tràn mép phải trang."""
    x0, y0, x1, y1 = line["box"]
    w, h = shape["w"], shape["h"]
    cx = min(x1 + shape["dx"], width - w / 2)
    cy = (y0 + y1) / 2 + shape["dy"]
    return [round(cx - w / 2, 1), round(cy - h / 2, 1), round(cx + w / 2, 1), round(cy + h / 2, 1)]
