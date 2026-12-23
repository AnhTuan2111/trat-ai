"""Chuẩn hoá ảnh trang trước khi tìm dòng chữ: cắt trang khỏi nền ảnh chụp, nắn về hướng chữ nằm ngang ở mọi góc
nghiêng, quay đúng chiều, cân lại độ sáng và phóng ảnh khi chữ quá nhỏ.

Trát trước đây chỉ nắn từng dòng (server/engine.py, _straighten), nên trang chụp nghiêng 30 độ trở lên thì model tìm
dòng cắt sai và model đọc chữ nhận chữ nằm chéo. Thứ tự các bước theo pipeline doc_preprocessor của PaddleOCR và các
công cụ deskew phổ biến: tìm trang, nắn nghiêng, quay chiều, rồi mới xử lý điểm ảnh.

Mọi bước ghi lại phép biến đổi hình học vào `Prepared.to_page`, ma trận 3x3 đưa toạ độ ảnh đã xử lý về toạ độ ảnh
gốc, để nơi gọi trả khung dòng theo ảnh người dùng gửi.
"""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import os

import cv2
import numpy as np
from PIL import Image

# OpenCV nhả khoá GIL khi chạy, nên những phép lặp trên từng góc quay, từng kênh màu chia cho nhiều thread là nhanh hẳn mà kết quả
# không đổi (issue #67)
_SPREAD = ThreadPoolExecutor(8, thread_name_prefix="preprocess")
ANALYSIS_SIDE = 1000  # cạnh dài của ảnh thu nhỏ dùng để đo góc và tìm trang
MIN_TEXT_HEIGHT = 22  # chữ thấp hơn chừng này điểm ảnh thì phóng ảnh lên trước khi tìm dòng
TARGET_TEXT_HEIGHT = 34
WHITE_PAPER = 245  # nền giấy sáng từ mức này ở mọi chỗ thì trang là bản scan sạch hay trang PDF, xem white_paper
MAX_SIDE = 4200  # phóng ảnh không vượt cạnh dài này, để model tìm dòng không quá chậm
LIGHT_TEXT_SHARE = 0.25  # phần sáng theo ngưỡng Otsu chiếm ít hơn chừng này diện tích thì trang là chữ sáng nền tối


@dataclass
class Prepared:
    image: Image.Image
    to_page: np.ndarray  # 3x3: toạ độ ảnh đã xử lý về toạ độ ảnh gốc
    steps: list[str] = field(default_factory=list)

    def map_points(self, pts) -> np.ndarray:
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        homo = np.hstack([pts, np.ones((len(pts), 1))]) @ self.to_page.T
        return homo[:, :2] / homo[:, 2:3]


def _gray_small(rgb: np.ndarray) -> tuple[np.ndarray, float]:
    scale = ANALYSIS_SIDE / max(rgb.shape[:2])
    scale = min(scale, 1.0)
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    return cv2.cvtColor(small, cv2.COLOR_RGB2GRAY), scale


def _ink(gray: np.ndarray) -> np.ndarray:
    """Mặt nạ mực chữ (255 là mực) theo ngưỡng thích nghi, nên chịu được bóng tay và dải sáng không đều."""
    block = max(15, (min(gray.shape) // 40) | 1)
    ink = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV, block, 12)
    # bỏ chấm nhiễu một điểm ảnh, giữ nét chữ
    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


# ---- tìm trang trong ảnh chụp

def _order(quad: np.ndarray) -> np.ndarray:
    """Bốn góc theo thứ tự trên trái, trên phải, dưới phải, dưới trái."""
    # Xếp theo góc quanh tâm rồi mới chọn góc trên trái. Cách lấy min, max của tổng và hiệu toạ độ chọn trùng một
    # điểm hai lần khi tờ giấy nghiêng gần 45 độ, ma trận nắn suy biến và prepare sập (ảnh 1137 của bộ ảnh xấu).
    quad = quad.reshape(4, 2).astype(np.float32)
    center = quad.mean(0)
    quad = quad[np.argsort(np.arctan2(quad[:, 1] - center[1], quad[:, 0] - center[0]))]
    return np.roll(quad, -int(np.argmin(quad.sum(1))), axis=0)


def find_page(rgb: np.ndarray) -> np.ndarray | None:
    """Tứ giác của tờ giấy trong ảnh chụp (toạ độ ảnh gốc), hay None khi ảnh đã là cả trang (bản scan, ảnh cắt sẵn).

    Tờ giấy sáng hơn nền bàn, nên tìm viền vùng sáng lớn nhất rồi xấp xỉ thành tứ giác lồi. Khung bảng trong bản scan
    cũng là một tứ giác lớn, nên chỉ nhận khi phần ngoài tứ giác gần như không có mực chữ: ngoài tờ giấy là nền bàn.
    """
    gray, scale = _gray_small(rgb)
    h, w = gray.shape
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    edges = cv2.Canny(blur, 40, 120)
    edges = cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    contours, _ = cv2.findContours(edges, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    best = None
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:5]:
        hull = cv2.convexHull(contour)
        peri = cv2.arcLength(hull, True)
        for eps in (0.02, 0.03, 0.05):
            approx = cv2.approxPolyDP(hull, eps * peri, True)
            if len(approx) == 4:
                break
        else:
            continue
        area = cv2.contourArea(approx)
        if not 0.2 * w * h <= area <= 0.92 * w * h:
            continue
        best = approx
        break
    if best is None:
        return None
    mask = np.zeros_like(gray)
    cv2.fillConvexPoly(mask, best.reshape(4, 2), 255)
    mask = cv2.erode(mask, np.ones((9, 9), np.uint8))  # viền tờ giấy không tính là mực
    ink = _ink(gray)
    outside = cv2.bitwise_and(ink, cv2.bitwise_not(cv2.dilate(mask, np.ones((25, 25), np.uint8))))
    inside = cv2.bitwise_and(ink, mask)
    out_area = max(1, int((mask == 0).sum()))
    in_area = max(1, int((mask > 0).sum()))
    if outside.sum() / 255 / out_area > 0.35 * (inside.sum() / 255 / in_area):
        return None  # ngoài tứ giác còn nhiều chữ: đó là khung bảng hay một phần trang, không phải mép giấy
    quad = _order(best / scale)
    sides = np.linalg.norm(quad - np.roll(quad, 1, axis=0), axis=1)
    if sides.min() < 0.1 * min(rgb.shape[:2]):
        return None  # tứ giác dẹt hay có hai góc gần trùng nhau thì nắn ra ảnh vô nghĩa
    # Tờ giấy chụp chéo vẫn có bốn góc trong khoảng 60-120 độ. Góc nhọn hơn thường là viền bàn tay, cây bút hay một
    # dải màu cắt ngang trang. Đo trên 11 ảnh có tứ giác ngày 18/12/2026: hai tứ giác sai có góc 50 độ, tứ giác đúng
    # lệch nhất là 71 độ.
    for k in range(4):
        a, b = quad[k - 1] - quad[k], quad[(k + 1) % 4] - quad[k]
        cos = float(np.dot(a, b) / max(np.linalg.norm(a) * np.linalg.norm(b), 1e-6))
        if not 60 <= np.degrees(np.arccos(np.clip(cos, -1, 1))) <= 120:
            return None
    if _same_paper_outside(rgb, gray, best.reshape(4, 2)):
        return None
    return quad


def _same_paper_outside(rgb: np.ndarray, gray: np.ndarray, quad_small: np.ndarray) -> bool:
    """Màu nền ngay ngoài mép tứ giác giống màu nền ngay trong mép: tứ giác là khung bảng hay một khối nằm giữa trang
    chứ không phải mép tờ giấy, vì ngoài mép giấy thật là mặt bàn, bàn tay hay nền tối.

    Đo trên 11 ảnh có tứ giác ngày 18/12/2026: ba khối giữa trang lệch màu 0-4,5 (thang Lab), tứ giác đúng trên ảnh chụp
    lệch 13 trở lên. Hai bản đã phẳng (tứ giác sát mép ảnh, ngoài là lề trắng) cũng bị loại, không mất gì vì ảnh không
    méo phối cảnh."""
    small = cv2.resize(rgb, (gray.shape[1], gray.shape[0]), interpolation=cv2.INTER_AREA)
    lab = cv2.cvtColor(small, cv2.COLOR_RGB2LAB).astype(np.float32)
    mask = np.zeros_like(gray)
    cv2.fillConvexPoly(mask, quad_small.astype(np.int32), 255)
    ink = _ink(gray) > 0
    near, far = np.ones((11, 11), np.uint8), np.ones((41, 41), np.uint8)
    outside = (cv2.dilate(mask, far) > 0) & ~(cv2.dilate(mask, near) > 0) & ~ink
    inside = (cv2.erode(mask, near) > 0) & ~(cv2.erode(mask, far) > 0) & ~ink
    if outside.sum() < 50 or inside.sum() < 50:
        return False  # tứ giác sát mép ảnh, không còn nền ngoài để so
    return float(np.linalg.norm(np.median(lab[outside], 0) - np.median(lab[inside], 0))) < 8


def _text_outside(rgb: np.ndarray, quad: np.ndarray, detect) -> float:
    """Phần độ dài dòng chữ (theo khung dò dòng trên ảnh thu nhỏ) có tâm nằm ngoài tứ giác."""
    scale = min(1.0, ESTIMATE_SIDE / max(rgb.shape[:2]))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    q = (np.asarray(quad) * scale).astype(np.float32)
    inside = outside = 0.0
    for p in detect(small):
        p = np.asarray(p, np.float64)
        length = float(np.linalg.norm(p[1] - p[0]))
        c = p.mean(0)
        if cv2.pointPolygonTest(q, (float(c[0]), float(c[1])), False) < 0:
            outside += length
        else:
            inside += length
    return outside / max(1.0, inside + outside)


def warp_page(rgb: np.ndarray, quad: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Nắn tứ giác về hình chữ nhật. Trả ảnh mới và ma trận đưa toạ độ ảnh mới về ảnh cũ."""
    tl, tr, br, bl = quad
    width = int(max(np.linalg.norm(tr - tl), np.linalg.norm(br - bl)))
    height = int(max(np.linalg.norm(bl - tl), np.linalg.norm(br - tr)))
    target = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    forward = cv2.getPerspectiveTransform(quad, target)
    out = cv2.warpPerspective(rgb, forward, (width, height), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    return out, np.linalg.inv(forward)


# ---- góc nghiêng của chữ

def _profile_score(ink: np.ndarray, angle: float) -> float:
    h, w = ink.shape
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    rotated = cv2.warpAffine(ink, m, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
    rows = rotated.sum(axis=1, dtype=np.float64)
    return float(np.sum(np.diff(rows) ** 2))


def text_angle(rgb: np.ndarray) -> float:
    """Góc (độ, ngược chiều kim đồng hồ) cần quay ảnh để dòng chữ nằm ngang, trong khoảng [-90, 90).

    Chiếu mực chữ lên trục dọc: khi dòng chữ nằm ngang thì hàng có chữ và khe giữa hai dòng xen nhau rõ nhất, nên tổng
    bình phương chênh lệch giữa hai hàng liền nhau lớn nhất (cách của các công cụ deskew theo projection profile). Dò
    cả nửa vòng nên bắt được trang nghiêng 73 độ; còn lại trang có thể lộn ngược, việc của `orientation`.
    """
    gray, _ = _gray_small(rgb)
    ink = _ink(gray)
    # chỉ giữ cụm cỡ chữ: bỏ khung bảng, đường kẻ dài, ảnh minh hoạ làm lệch phép chiếu
    count, labels, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    keep = np.zeros(count, bool)
    if count > 1:
        sizes = np.maximum(stats[1:, cv2.CC_STAT_WIDTH], stats[1:, cv2.CC_STAT_HEIGHT])
        limit = max(8, float(np.percentile(sizes, 95)) * 2)
        keep[1:] = (sizes <= limit) & (stats[1:, cv2.CC_STAT_AREA] >= 4)
    ink = np.where(keep[labels], 255, 0).astype(np.uint8)
    side = int(np.hypot(*ink.shape)) + 2  # đặt giữa một khung vuông để quay không mất góc
    canvas = np.zeros((side, side), np.uint8)
    y0, x0 = (side - ink.shape[0]) // 2, (side - ink.shape[1]) // 2
    canvas[y0:y0 + ink.shape[0], x0:x0 + ink.shape[1]] = ink
    small = cv2.resize(canvas, None, fx=0.5, fy=0.5, interpolation=cv2.INTER_AREA)
    coarse = np.arange(-90, 90, 1.0)
    scores = list(_SPREAD.map(lambda a: _profile_score(small, a), coarse))
    best = float(coarse[int(np.argmax(scores))])
    fine = np.arange(best - 1.0, best + 1.01, 0.1)
    scores = list(_SPREAD.map(lambda a: _profile_score(canvas, a), fine))
    angle = float(fine[int(np.argmax(scores))])
    return ((angle + 90) % 180) - 90


def rotate(rgb: np.ndarray, angle: float) -> tuple[np.ndarray, np.ndarray]:
    """Quay ảnh quanh tâm, nới khung để không mất góc nào, nền điền bằng màu viền. Trả ảnh và ma trận về ảnh cũ."""
    h, w = rgb.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    cos, sin = abs(m[0, 0]), abs(m[0, 1])
    nw, nh = int(h * sin + w * cos + 0.5), int(h * cos + w * sin + 0.5)
    m[0, 2] += nw / 2 - w / 2
    m[1, 2] += nh / 2 - h / 2
    border = tuple(int(v) for v in np.median(np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]), axis=0))
    out = cv2.warpAffine(rgb, m, (nw, nh), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_CONSTANT, borderValue=border)
    forward = np.vstack([m, [0, 0, 1]])
    return out, np.linalg.inv(forward)


# ---- phối cảnh đo từ dòng chữ

ESTIMATE_SIDE = 1280  # cạnh dài của ảnh thu nhỏ dùng để dò dòng lúc đo phối cảnh
MIN_PERSPECTIVE_LINES = 6  # ít dòng hơn thì không đủ căn cứ đo phối cảnh, để nguyên ảnh
MIN_WARP_SHIFT = 0.006  # góc ảnh dịch đi ít hơn chừng này (theo đường chéo ảnh) thì coi như ảnh đã phẳng


def _line_through(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """Đường thẳng qua hai điểm, toạ độ thuần nhất, chuẩn hoá để a*a + b*b = 1."""
    line = np.cross([p[0], p[1], 1.0], [q[0], q[1], 1.0])
    return line / max(float(np.hypot(line[0], line[1])), 1e-9)


AGREE_DEGREES = 1.5  # đường lệch khỏi hướng tới điểm chụm ít hơn chừng này thì tính là thuộc cùng mặt giấy
MIN_AGREE_SHARE = 0.5  # dưới nửa số dòng cùng chụm về một điểm: ảnh có nhiều tờ giấy nhiều hướng, không nắn cả ảnh


def _vanishing_point(lines: np.ndarray, weights: np.ndarray, mids: np.ndarray,
                     tolerance: np.ndarray | float = AGREE_DEGREES) -> tuple[np.ndarray | None, float, int]:
    """Điểm chụm của một nhóm đường thẳng vốn song song trên giấy (toạ độ thuần nhất, có thể nằm ở vô cực), kèm phần
    trọng số và số đường đồng thuận với điểm ấy (lệch dưới AGREE_DEGREES).

    Lấy véc tơ riêng nhỏ nhất của tổng có trọng số l*l^T, rồi bỏ những đường lệch hướng nhiều so với điểm chụm vừa tìm
    (dòng tiêu đề in chéo, khung dấu) và tính lại. Độ lệch đo bằng góc giữa đường ấy và hướng từ trung điểm của nó tới
    điểm chụm, nên điểm chụm ở gần hay ở vô cực đều so được như nhau."""
    keep = np.ones(len(lines), bool)
    vp, off = None, None
    for _ in range(4):
        if keep.sum() < 2:
            break
        m = (lines[keep] * weights[keep, None]).T @ lines[keep]
        vp = np.linalg.eigh(m)[1][:, 0]
        to_vp = vp[:2][None, :] - mids * vp[2]  # hướng từ trung điểm tới điểm chụm, đúng cả khi vp[2] = 0
        direction = np.stack([lines[:, 1], -lines[:, 0]], axis=1)
        cos = np.abs(np.sum(direction * to_vp, axis=1)) / np.maximum(np.linalg.norm(to_vp, axis=1), 1e-9)
        off = np.degrees(np.arccos(np.clip(cos, 0, 1)))
        limit = max(1.0, 3 * float(np.median(off[keep])))
        new = off <= limit
        if (new == keep).all():
            break
        keep = new
    if vp is None:
        return None, 0.0, 0
    agree = off < tolerance
    return vp, float(weights[agree].sum() / max(weights.sum(), 1e-9)), int(agree.sum())


def _angle_off(vp: np.ndarray, lines: np.ndarray, mids: np.ndarray) -> np.ndarray:
    """Góc (độ) giữa mỗi đường và hướng từ trung điểm của nó tới điểm chụm vp."""
    to_vp = vp[:2][None, :] - mids * vp[2]
    direction = np.stack([lines[:, 1], -lines[:, 0]], axis=1)
    cos = np.abs(np.sum(direction * to_vp, axis=1)) / np.maximum(np.linalg.norm(to_vp, axis=1), 1e-9)
    return np.degrees(np.arccos(np.clip(cos, 0, 1)))


def _ransac_point(lines: np.ndarray, weights: np.ndarray, mids: np.ndarray) -> tuple[np.ndarray | None, int]:
    """Điểm chụm của nhóm đường dọc khi trong nhóm lẫn nhiều đường nhiễu (nét chữ, cành cây, mép bóng). Thử giao điểm
    của từng cặp đường, giữ điểm được nhiều trọng số đồng thuận nhất, rồi tính lại trên các đường đồng thuận."""
    rng = np.random.default_rng(0)
    p = weights / weights.sum()
    best, best_score = None, 0.0
    for _ in range(300):
        i, j = rng.choice(len(lines), 2, replace=False, p=p)
        vp = np.cross(lines[i], lines[j])
        if np.linalg.norm(vp) < 1e-12:
            continue
        vp = vp / np.linalg.norm(vp)
        score = float(weights[_angle_off(vp, lines, mids) < AGREE_DEGREES].sum())
        if score > best_score:
            best, best_score = vp, score
    if best is None:
        return None, 0
    agree = _angle_off(best, lines, mids) < AGREE_DEGREES
    if agree.sum() >= 2:
        m = (lines[agree] * weights[agree, None]).T @ lines[agree]
        best = np.linalg.eigh(m)[1][:, 0]
    return best, int((_angle_off(best, lines, mids) < AGREE_DEGREES).sum())


def _margin_lines(ends: np.ndarray, height: float) -> list[tuple[np.ndarray, float]]:
    """Đường lề: nhiều đầu dòng thẳng hàng (lề trái của đoạn văn, lề phải của đoạn căn đều). Dò bằng RANSAC trên các
    đầu dòng; mỗi đường giữ được từ bốn đầu dòng trở lên thì trả đường ấy và số đầu dòng nằm trên nó."""
    found, pts = [], ends.copy()
    rng = np.random.default_rng(0)
    for _ in range(3):
        if len(pts) < 4:
            break
        best, best_in = None, None
        for _ in range(200):
            i, j = rng.choice(len(pts), 2, replace=False)
            if abs(pts[i][1] - pts[j][1]) < 2 * height:
                continue
            line = _line_through(pts[i], pts[j])
            if abs(line[1]) > 0.5:  # đường lề phải gần dọc, lệch quá 30 độ thì bỏ
                continue
            inside = np.abs(np.hstack([pts, np.ones((len(pts), 1))]) @ line) < 0.6 * height
            if best_in is None or inside.sum() > best_in.sum():
                best, best_in = line, inside
        if best is None or best_in.sum() < 4:
            break
        sel = pts[best_in]
        # khớp lại bằng bình phương tối thiểu x theo y trên các điểm đã giữ
        coef = np.polyfit(sel[:, 1], sel[:, 0], 1)
        y0, y1 = sel[:, 1].min(), sel[:, 1].max()
        found.append((_line_through(np.array([np.polyval(coef, y0), y0]), np.array([np.polyval(coef, y1), y1])),
                      float(best_in.sum())))
        pts = pts[~best_in]
    return found


def _long_verticals(rgb: np.ndarray, height: float) -> list[tuple[np.ndarray, float]]:
    """Đoạn thẳng dài gần dọc trong ảnh: mép giấy, mép màn hình, đường kẻ bảng. Chúng vốn song song với lề trang nên
    cũng chụm về điểm chụm dọc."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    segments = cv2.createLineSegmentDetector().detect(gray)[0]
    found = []
    if segments is None:
        return found
    for x0, y0, x1, y1 in segments.reshape(-1, 4):
        length = float(np.hypot(x1 - x0, y1 - y0))
        if length < max(6 * height, 0.12 * gray.shape[0]):
            continue
        if abs(x1 - x0) > 0.5 * abs(y1 - y0):  # lệch khỏi phương dọc quá chừng 27 độ
            continue
        found.append((_line_through(np.array([x0, y0]), np.array([x1, y1])), length / height))
    return found


@dataclass
class Perspective:
    homography: np.ndarray  # 3x3, toạ độ ảnh vào sang toạ độ ảnh đã nắn
    size: tuple[int, int]  # (rộng, cao) của ảnh đã nắn
    depth: float  # chữ ở chỗ xa nhỏ hơn chữ ở chỗ gần bao nhiêu phần, 0 là ảnh chụp thẳng
    lines: int  # số dòng dùng để đo


def estimate_perspective(rgb: np.ndarray, detect, turned: bool = False) -> Perspective | None:
    """Phép nắn phối cảnh cho cả ảnh, đo từ dòng chữ khi ảnh không có mép giấy để `find_page` bám vào.

    Trên tờ giấy, các dòng chữ song song với nhau, còn lề trái, lề phải và mép giấy song song với nhau và vuông góc với
    dòng chữ. Chụp chéo thì mỗi nhóm chụm về một điểm (điểm chụm). Đường nối hai điểm chụm là đường chân trời của mặt
    giấy; đẩy đường ấy ra vô cực rồi xoay, kéo cho hai nhóm về ngang và dọc là nắn được cả tờ, theo cách nắn phối cảnh
    từ điểm chụm của Hartley và Zisserman (Multiple View Geometry, mục 2.7). detect nhận ảnh RGB và trả các khung bốn
    điểm của dòng chữ; trả None khi không đủ dòng hay ảnh đã gần phẳng."""
    h, w = rgb.shape[:2]
    scale = min(1.0, ESTIMATE_SIDE / max(h, w))
    small = cv2.resize(rgb, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else rgb
    polys = [np.asarray(p, np.float64) for p in detect(small)]
    sizes = [(np.ptp(p[:, 0]), np.ptp(p[:, 1])) for p in polys]
    if not turned and sum(bh >= 2 * bw for bw, bh in sizes) > 2 * sum(bw >= 2 * bh for bw, bh in sizes):
        # Dòng chữ đang nằm dọc: bước nắn nghiêng bám vào đường kẻ dọc (khung bảng, bảng tin) thay vì dòng chữ. Quay 90
        # độ rồi đo lại; chiều xuôi hay ngược để bước quay chiều quyết sau.
        rotated, back = turn(rgb, 90)
        persp = estimate_perspective(rotated, detect, turned=True)
        if persp is not None:
            persp.homography = persp.homography @ np.linalg.inv(back)
        return persp
    rows = []
    for p in polys:
        width = np.linalg.norm(p[1] - p[0]) + np.linalg.norm(p[2] - p[3])
        thick = np.linalg.norm(p[3] - p[0]) + np.linalg.norm(p[2] - p[1])
        if width < 4 * thick or width < 80:
            continue
        left, right = (p[0] + p[3]) / 2, (p[1] + p[2]) / 2
        rows.append((left, right, width / 2, thick / 2))
    if len(rows) < MIN_PERSPECTIVE_LINES:
        return None
    left = np.array([r[0] for r in rows]); right = np.array([r[1] for r in rows])
    length = np.array([r[2] for r in rows]); text_h = float(np.median([r[3] for r in rows]))
    lines = np.array([_line_through(a, b) for a, b in zip(left, right)])
    # Khung dòng ngắn đo hướng kém chính xác (lệch một điểm ảnh ở đầu khung đã thành vài độ), nên dòng càng ngắn so
    # với bề dày thì càng được lệch nhiều mà vẫn tính là đồng thuận.
    thick = np.array([r[3] for r in rows])
    tolerance = np.maximum(AGREE_DEGREES, np.degrees(np.arctan(0.3 * thick / length)))
    vp_h, share, _ = _vanishing_point(lines, length, (left + right) / 2, tolerance)
    if vp_h is None or share < MIN_AGREE_SHARE:
        return None
    verticals = _margin_lines(left, text_h) + _margin_lines(right, text_h) + _long_verticals(small, text_h)
    vp_v = None
    diag = float(np.hypot(*small.shape[:2]))
    center = np.array([small.shape[1] / 2, small.shape[0] / 2, 1.0])
    if len(verticals) >= 3:
        vl = np.array([v[0] for v in verticals]); vw = np.array([v[1] for v in verticals])
        # trung điểm của từng đường dọc trong khung ảnh, để đo độ lệch so với điểm chụm
        ys = np.full(len(vl), small.shape[0] / 2)
        xs = -(vl[:, 1] * ys + vl[:, 2]) / np.where(np.abs(vl[:, 0]) < 1e-9, 1e-9, vl[:, 0])
        vp_v, agree_v = _ransac_point(vl, vw, np.stack([xs, ys], 1))
        # Điểm chụm dọc chỉ tin khi có từ ba đường dọc đồng thuận và nó nằm xa ảnh: máy ảnh cầm tay ít khi ngửa tới
        # mức các cạnh dọc chụm về một điểm cách tâm ảnh chưa tới một đường chéo. Đường dọc nhiễu (nét chữ, cành cây)
        # hay kéo điểm chụm vào sát ảnh, nắn ra trang méo.
        if vp_v is not None:
            far = abs(vp_v[2]) < 1e-9 or np.linalg.norm(vp_v[:2] / vp_v[2] - center[:2]) > diag
            if agree_v < 3 or not far:
                vp_v = None
            limit = float(os.environ.get("TRAT_VFAR", "0"))
            if vp_v is not None and limit > 0:
                # lab: dòng chữ song song hẳn (điểm chụm ngang rất xa) mà đường dọc chụm gần: hay gặp ở poster, ảnh
                # chụp màn hình phẳng, đường dọc lấy từ lề chữ căn giữa hay khung bo tròn
                h_far = abs(vp_h[2]) < 1e-9 or np.linalg.norm(vp_h[:2] / vp_h[2] - center[:2]) > 100 * diag
                if h_far and abs(vp_v[2]) > 1e-9 and np.linalg.norm(vp_v[:2] / vp_v[2] - center[:2]) < limit * diag:
                    vp_v = None
    if vp_v is None:
        # không có đường dọc nào: coi các đường dọc vuông góc với hướng chữ, chỉ sửa được độ chụm theo phương ngang
        direction = np.array([vp_h[0] - vp_h[2] * small.shape[1] / 2, vp_h[1] - vp_h[2] * small.shape[0] / 2])
        vp_v = np.array([-direction[1], direction[0], 0.0])
    horizon = np.cross(vp_h, vp_v)
    if abs(horizon @ center) < 1e-9:
        return None
    horizon = horizon / (horizon @ center)
    corners = np.array([[0, 0, 1], [small.shape[1], 0, 1], [small.shape[1], small.shape[0], 1], [0, small.shape[0], 1]],
                       float)
    if (corners @ horizon).min() <= 0.2:  # đường chân trời cắt qua ảnh hay sát ảnh: đo sai, không nắn
        return None
    proj = np.array([[1, 0, 0], [0, 1, 0], horizon], float)
    dh, dv = (proj @ vp_h)[:2], (proj @ vp_v)[:2]
    dh = dh / np.linalg.norm(dh) * (1 if dh[0] >= 0 else -1)
    dv = dv / np.linalg.norm(dv) * (1 if dv[1] >= 0 else -1)
    if abs(float(np.cross(dh, dv))) < 0.5:  # hai hướng gần trùng nhau: đo sai
        return None
    affine = np.eye(3)
    affine[:2, :2] = np.linalg.inv(np.stack([dh, dv], axis=1))
    homography = affine @ proj @ np.diag([scale, scale, 1.0])  # từ ảnh gốc, qua ảnh thu nhỏ
    # giữ cỡ chữ: chiều cao chữ trung vị sau khi nắn bằng trước khi nắn
    def local_scale(pt):
        jac = np.empty((2, 2))
        base = homography @ np.array([pt[0], pt[1], 1.0])
        for k in range(2):
            d = np.array([pt[0], pt[1], 1.0]); d[k] += 1
            moved = homography @ d
            jac[:, k] = moved[:2] / moved[2] - base[:2] / base[2]
        return float(np.sqrt(abs(np.linalg.det(jac))))
    text_pts = np.vstack([left, right]) / scale
    scales = np.array([local_scale(p) for p in text_pts])
    homography = np.diag([1 / np.median(scales), 1 / np.median(scales), 1.0]) @ homography
    depth = float(1 - scales.min() / scales.max())
    def warped(pts):
        out = np.hstack([pts, np.ones((len(pts), 1))]) @ homography.T
        return out[:, :2] / out[:, 2:3]

    full = warped(np.array([[0, 0], [w, 0], [w, h], [0, h]], float))
    # Chỉ giữ vùng có chữ cộng một lề: phía xa của ảnh chụp chéo (mặt bàn, tường) bị kéo giãn rất lớn khi nắn, giữ cả
    # thì ảnh phình to còn chữ thì bị thu nhỏ ở bước phóng ảnh sau đó.
    text = warped(np.vstack([p / scale for p in polys]))
    pad = max(4 * text_h / scale, 0.03 * max(w, h))
    x0, y0 = max(full[:, 0].min(), text[:, 0].min() - pad), max(full[:, 1].min(), text[:, 1].min() - pad)
    x1, y1 = min(full[:, 0].max(), text[:, 0].max() + pad), min(full[:, 1].max(), text[:, 1].max() + pad)
    homography = np.array([[1, 0, -x0], [0, 1, -y0], [0, 0, 1]]) @ homography
    size = (int(np.ceil(x1 - x0)), int(np.ceil(y1 - y0)))
    if size[0] * size[1] > 3 * w * h:  # ảnh nắn ra phình quá ba lần: đo sai
        return None
    moved = np.array([[0, 0, 1], [w, 0, 1], [w, h, 1], [0, h, 1]], float) @ homography.T
    moved = moved[:, :2] / moved[:, 2:3]
    original = np.array([[0, 0], [w, 0], [w, h], [0, h]], float)
    # so hình dạng, không so vị trí: bỏ dịch chuyển và co giãn chung rồi xem bốn góc lệch bao nhiêu
    a = (moved - moved.mean(0)) / np.linalg.norm(moved - moved.mean(0))
    b = (original - original.mean(0)) / np.linalg.norm(original - original.mean(0))
    if float(np.abs(a - b).max()) < MIN_WARP_SHIFT:
        return None
    return Perspective(homography, size, depth, len(rows))


def warp_perspective(rgb: np.ndarray, persp: Perspective) -> tuple[np.ndarray, np.ndarray]:
    """Nắn ảnh theo phép đo được. Trả ảnh mới và ma trận đưa toạ độ ảnh mới về ảnh cũ."""
    border = tuple(int(v) for v in np.median(np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]]), axis=0))
    out = cv2.warpPerspective(rgb, persp.homography, persp.size, flags=cv2.INTER_CUBIC,
                              borderMode=cv2.BORDER_CONSTANT, borderValue=border)
    return out, np.linalg.inv(persp.homography)


# ---- quay chiều 0, 90, 180, 270

_ORIENT = None


def orientation(rgb: np.ndarray) -> int:
    """Góc (0, 90, 180, 270) model PP-LCNet_x1_0_doc_ori của PaddleOCR đoán trang đang bị quay."""
    global _ORIENT
    if _ORIENT is None:
        from paddleocr import DocImgOrientationClassification
        _ORIENT = DocImgOrientationClassification(model_name="PP-LCNet_x1_0_doc_ori", device="cpu")
    result = _ORIENT.predict(rgb[:, :, ::-1].copy())[0]
    return int(result["label_names"][0])


def turn(rgb: np.ndarray, degrees: int) -> tuple[np.ndarray, np.ndarray]:
    """Quay ảnh theo bội của 90 độ ngược chiều kim đồng hồ để đưa trang về chiều đọc, kèm ma trận về ảnh cũ."""
    h, w = rgb.shape[:2]
    k = (degrees // 90) % 4
    out = np.ascontiguousarray(np.rot90(rgb, k))
    # điểm (x, y) của ảnh mới ứng với điểm nào của ảnh cũ
    back = {0: [[1, 0, 0], [0, 1, 0]],
            1: [[0, -1, w - 1], [1, 0, 0]],
            2: [[-1, 0, w - 1], [0, -1, h - 1]],
            3: [[0, 1, 0], [-1, 0, h - 1]]}[k]
    return out, np.vstack([np.float64(back), [0, 0, 1]])


# ---- điểm ảnh

def light_on_dark(rgb: np.ndarray) -> bool:
    """Trang chữ sáng trên nền tối (poster chữ vàng trên nền đỏ, ảnh chụp màn hình chế độ tối). Tách trang làm hai
    phần sáng và tối theo ngưỡng Otsu: nền chiếm phần lớn diện tích, chữ là phần nhỏ, nên phần sáng chỉ chiếm phần nhỏ
    thì chữ là chữ sáng."""
    gray, _ = _gray_small(rgb)
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    return float(np.mean(bright > 0)) < LIGHT_TEXT_SHARE


def _shade(short: int) -> int:
    """Cỡ nhân ước lượng nền giấy, lớn hơn nét chữ, theo cạnh ngắn của trang."""
    return max(15, (short // 30) | 1)


def white_paper(rgb: np.ndarray) -> np.ndarray | None:
    """Nền giấy ước lượng trên ảnh thu nhỏ bốn lần khi nền trắng đều khắp trang, không thì None.

    Trang PDF và bản scan sạch có nền từ 250 trở lên ở mọi chỗ; ảnh chụp thì không, vì ánh sáng và bóng tay (24/12/2026: 25 trang tờ
    khai scan thấp nhất 253, 60 ảnh chụp và ảnh web của golden cao nhất 213). Nên nền trắng đều là trang phẳng, khỏi nắn phối cảnh."""
    h, w = rgb.shape[:2]
    k = (_shade(min(h, w)) // 4) | 1
    small = cv2.resize(rgb, (max(1, w // 4), max(1, h // 4)), interpolation=cv2.INTER_AREA)
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k)))
    return paper if paper.min() >= WHITE_PAPER else None


def even_light(rgb: np.ndarray, paper: np.ndarray | None = None) -> np.ndarray:
    """Chia mỗi kênh màu cho nền ước lượng của nó, để bóng tay, dải đèn máy scan và giấy ố về cùng một nền trắng mà
    chữ vẫn đậm như cũ và mực đỏ vẫn đỏ. Nền ước lượng là ảnh sau phép đóng hình thái với nhân lớn hơn nét chữ, nên
    cách này chỉ đúng với chữ tối trên nền sáng: `prepare` bỏ bước này khi `light_on_dark` báo trang ngược lại, vì
    phép đóng khi ấy lấy chính màu chữ làm nền và chia ra chữ trắng trên nền trắng."""
    h, w = rgb.shape[:2]
    k = _shade(min(h, w))
    # Nền đã trắng đều (white_paper) thì phép chia gần như không đổi gì: nền ước lượng trên ảnh thu nhỏ là đủ, nhanh gấp mười lần. Ảnh
    # chụp thì tính đủ cỡ, vì tính tắt làm OCR sai thêm (golden 61 trang: 1.111 dòng đúng thay vì 1.129).
    if paper is not None:
        paper = cv2.resize(cv2.GaussianBlur(paper, (0, 0), k / 12), (w, h), interpolation=cv2.INTER_LINEAR)
        return cv2.divide(rgb, paper, scale=255)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    out = np.empty_like(rgb)

    def divide(c: int) -> None:
        channel = rgb[:, :, c]
        background = cv2.morphologyEx(channel, cv2.MORPH_CLOSE, kernel)
        background = cv2.GaussianBlur(background, (0, 0), k / 3)
        out[:, :, c] = np.clip(channel.astype(np.float32) / np.maximum(background, 1) * 255, 0, 255).astype(np.uint8)

    list(_SPREAD.map(divide, range(3)))
    return out


def text_height(rgb: np.ndarray) -> float | None:
    """Chiều cao trung vị của cụm mực cỡ chữ, theo điểm ảnh của ảnh gốc; None khi gần như không có chữ."""
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ink = _ink(gray)
    count, _, stats, _ = cv2.connectedComponentsWithStats(ink, connectivity=8)
    if count < 30:
        return None
    heights = stats[1:, cv2.CC_STAT_HEIGHT]
    widths = stats[1:, cv2.CC_STAT_WIDTH]
    letters = heights[(heights >= 4) & (widths <= heights * 3) & (heights < gray.shape[0] / 10)]
    return float(np.median(letters)) if len(letters) >= 30 else None


def prepare(image: Image.Image, find_sheet: bool = True, deskew: bool = True, orient: bool = True,
            light: bool = True, upscale: bool = True, detect=None) -> Prepared:
    """detect (ảnh RGB vào, khung bốn điểm của dòng chữ ra) bật bước đo phối cảnh từ dòng chữ khi không thấy mép
    giấy; để None thì chỉ nắn nghiêng như trước."""
    rgb = np.array(image.convert("RGB"))
    to_page = np.eye(3)
    steps = []
    page = False
    if find_sheet:
        quad = find_page(rgb)
        guard = float(os.environ.get("TRAT_PAGE_GUARD", "0"))
        if quad is not None and detect is not None and guard > 0 and _text_outside(rgb, quad, detect) >= guard:
            # lab: còn chữ ngoài tứ giác (poster, ảnh màn hình có khung, tứ giác giữa trang) thì không cắt theo nó
            steps.append("page rejected")
            quad = None
        if quad is not None:
            rgb, back = warp_page(rgb, quad)
            to_page = to_page @ back
            steps.append("page")
            page = True
    if deskew:
        angle = text_angle(rgb)
        if abs(angle) >= 0.3:
            rgb, back = rotate(rgb, angle)
            to_page = to_page @ back
            steps.append(f"deskew {angle:.1f}")
    if detect is not None and not page:
        persp = estimate_perspective(rgb, detect)
        if persp is not None:
            rgb, back = warp_perspective(rgb, persp)
            to_page = to_page @ back
            steps.append(f"perspective depth {persp.depth:.0%} from {persp.lines} lines")
    if orient:
        degrees = orientation(rgb)
        if degrees:
            rgb, back = turn(rgb, degrees)
            to_page = to_page @ back
            steps.append(f"turn {degrees}")
    paper = white_paper(rgb)
    if paper is not None:
        steps.append("flat")
    if light and not light_on_dark(rgb):
        rgb = even_light(rgb, paper)
        steps.append("light")
    if upscale:
        height = text_height(rgb)
        if height and height < MIN_TEXT_HEIGHT:
            factor = min(TARGET_TEXT_HEIGHT / height, MAX_SIDE / max(rgb.shape[:2]))
            if factor > 1.15:
                rgb = cv2.resize(rgb, None, fx=factor, fy=factor, interpolation=cv2.INTER_CUBIC)
                to_page = to_page @ np.diag([1 / factor, 1 / factor, 1.0])
                steps.append(f"upscale {factor:.2f}")
    return Prepared(Image.fromarray(rgb), to_page, steps)
