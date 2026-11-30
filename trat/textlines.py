"""Ghép các mẩu chữ có box (từ lớp text PDF hay từ OCR) thành chữ của trang, mỗi hàng một dòng.

Dùng chung cho scripts.doc_text (lấy chữ để train) và server/provider.py (trả lời model trat-ocr).
"""
from trat.layout_rules import Piece


def to_lines(pieces: list[Piece]) -> str:
    """Gom mẩu chữ thành hàng theo toạ độ y, trong hàng xếp theo x; hai cột cùng hàng cách nhau bằng " | ". Mẩu nghiêng
    (dấu đóng chéo) đứng riêng một hàng: hình chữ nhật bao quanh nó cao gấp mấy dòng chữ nên sẽ dính vào mọi hàng nó
    chồng lên (issue #14)."""
    rows: list[list[Piece]] = []
    for piece in sorted(pieces, key=lambda p: (p.box[1] + p.box[3]) / 2):
        if rows and not piece.tilted and not rows[-1][-1].tilted:
            last = rows[-1][-1]
            overlap = min(last.box[3], piece.box[3]) - max(last.box[1], piece.box[1])
            if overlap > 0.5 * min(last.box[3] - last.box[1], piece.box[3] - piece.box[1]):
                rows[-1].append(piece)
                continue
        rows.append([piece])
    lines = []
    for row in rows:
        row.sort(key=lambda p: p.box[0])
        height = max(p.box[3] - p.box[1] for p in row)
        text = row[0].text
        for left, right in zip(row, row[1:]):
            text += (" | " if right.box[0] - left.box[2] > 3 * height else " ") + right.text
        lines.append(text)
    return "\n".join(lines)
