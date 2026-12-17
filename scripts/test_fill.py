"""Test cho trat/fill.py (issue #52): tách dòng số, dòng ngày thành từng chỗ trống, chữ ghi vào mỗi chỗ (số 0 theo Nghị
định 30), ngày không có thật, ô đã có chữ chỉ ghi khi bấm Đổi, cả dòng khi văn bản thiếu dòng, và mỗi gợi ý thể thức một
ca có, một ca không. Không cần model hay dữ liệu ở máy.
Chạy: python -m scripts.test_fill
"""
from trat import fill
from trat.fill import Row, Word


def row(text: str, box=(20.0, 14.0, 40.0, 16.0), baseline=15.6) -> Row:
    return Row(text, list(box), baseline=baseline)


def worded(*parts: tuple[str, float, float], y=(15.0, 16.7)) -> Row:
    """Hàng có khung từng từ: parts là (chữ, x0, x1)."""
    words = [Word(t, [a, y[0], b, y[1]]) for t, a, b in parts]
    return Row(" ".join(t for t, _, _ in parts), [parts[0][1], y[0], parts[-1][2], y[1]], words, baseline=16.4)


def has(hints: list[dict], part: str) -> bool:
    return any(part in h["text"] for h in hints)


BLANK_DATE = worded(("Hà", 57, 59), ("Nội,", 59.5, 63), ("ngày", 64, 68), ("…", 69, 71), ("tháng", 72, 77), ("…", 78, 80),
                    ("năm", 81, 85), ("20…", 86, 89))
BLANK_NUMBER = worded(("Số:", 25, 28), ("/QĐ-UBND", 33, 42))
REPORT_NUMBER = worded(("Số:", 21, 23.6), ("…..", 24.4, 26.2), ("/BC-……", 26.4, 33.6))
REPORT_DATE = worded(("……..,", 58, 64.7), ("ngày", 65, 69), ("…", 70, 72), ("tháng", 72.5, 76.5), ("…", 77, 79),
                     ("năm", 79.5, 83), ("20…", 83.5, 86.5))


def test_slots() -> None:
    n = fill.number_slots(BLANK_NUMBER)
    assert set(n) == {"NUMBER"} and n["NUMBER"]["align"] == "right" and not n["NUMBER"]["filled"]
    assert 28 <= n["NUMBER"]["box"][0] < 29 and 32.5 < n["NUMBER"]["box"][2] <= 33
    d = fill.date_slots(BLANK_DATE)
    assert set(d) == {"PLACE", "DAY", "MONTH", "YEAR"}
    assert d["PLACE"]["filled"] and d["PLACE"]["current"] == "Hà Nội"
    assert 68 <= d["DAY"]["box"][0] and d["DAY"]["box"][2] <= 72, d["DAY"]
    assert 77 <= d["MONTH"]["box"][0] and d["MONTH"]["box"][2] <= 81, d["MONTH"]
    assert d["YEAR"]["prefix"] == "20" and not d["YEAR"]["filled"]
    r = fill.number_slots(REPORT_NUMBER)
    assert set(r) == {"NUMBER", "SYMBOL"} and r["SYMBOL"]["prefix"] == "BC-"
    p = fill.date_slots(REPORT_DATE)
    assert not p["PLACE"]["filled"] and p["PLACE"]["align"] == "right"
    full = fill.date_slots(worded(("Hà", 57, 59), ("Nội,", 59.5, 63), ("ngày", 64, 68), ("04", 69, 71), ("tháng", 72, 77),
                                  ("9", 78, 79), ("năm", 81, 85), ("2026", 86, 90)))
    assert full["DAY"]["filled"] and full["MONTH"]["filled"] and full["YEAR"]["filled"] and full["YEAR"]["prefix"] == ""
    assert fill.number_slots(worded(("Số:", 25, 28), ("1722/QĐ-TTg", 28.5, 40)))["NUMBER"]["filled"]
    assert fill.number_slots(row("Quyết định")) == {}


def test_texts() -> None:
    v = {"issueNumber": "5", "symbol": "BC-UBND", "place": "Hà Nội", "day": 3, "month": 2, "year": 2026}
    n = fill.number_slots(REPORT_NUMBER)
    assert fill.slot_text("NUMBER", n["NUMBER"], v) == "05"
    assert fill.slot_text("NUMBER", n["NUMBER"], {"issueNumber": "123"}) == "123"
    assert fill.slot_text("SYMBOL", n["SYMBOL"], v) == "UBND"
    assert fill.slot_text("SYMBOL", n["SYMBOL"], {"symbol": "BC - UBND"}) == "UBND"
    d = fill.date_slots(BLANK_DATE)
    assert fill.slot_text("DAY", d["DAY"], v) == "03"
    assert fill.slot_text("MONTH", d["MONTH"], v) == "02"
    assert fill.slot_text("MONTH", d["MONTH"], {"month": 9}) == "9"
    assert fill.slot_text("YEAR", d["YEAR"], v) == "26"
    assert fill.slot_text("DAY", d["DAY"], {"issueDate": "2026-12-15"}) == "15"
    assert fill.line_text("NUMBER", {"issueNumber": "7", "symbol": "UBND"}) == "Số: 07/UBND"
    assert fill.line_text("DATE", {"day": 15, "month": 12, "year": 2026, "place": "Hà Nội"}) == "Hà Nội, ngày 15 tháng 12 năm 2026"
    assert fill.line_text("DATE", {"day": 5, "month": 1, "year": 2026}) == "ngày 05 tháng 01 năm 2026"
    assert fill.line_text("DATE", {"day": 31, "month": 2, "year": 2026}) is None


def test_analyze() -> None:
    zones = [{"page": 1, "kind": "NUMBER", "box": [28.5, 14.9, 32.8, 16.8], "confidence": 0.9},
             {"page": 1, "kind": "DATE", "box": [68.5, 15.0, 84.0, 16.8], "confidence": 0.9}]
    rows = [BLANK_NUMBER, BLANK_DATE]
    out = fill.analyze(zones, rows, 1, {"issueNumber": "5", "day": 15, "month": 12, "year": 2026})
    assert [w["key"] for w in out["writes"]] == ["NUMBER", "DAY", "MONTH", "YEAR"], out["writes"]
    assert all(w["baseline"] == 16.4 for w in out["writes"])
    # ngày không có thật: báo lỗi, không ghi ô nào của dòng ngày
    bad = fill.analyze(zones, rows, 1, {"issueNumber": "5", "day": 30, "month": 2, "year": 2030})
    assert bad["errors"] == ["Tháng 2 năm 2030 không có ngày 30"] and [w["key"] for w in bad["writes"]] == ["NUMBER"]
    # ô đã có chữ chỉ ghi khi người dùng bấm Đổi
    old = [worded(("Số:", 25, 28), ("1722/QĐ-TTg", 28.5, 40))]
    assert fill.analyze(zones, old, 1, {"issueNumber": "1723"})["writes"] == []
    assert [w["text"] for w in fill.analyze(zones, old, 1, {"issueNumber": "1723", "edit": ["NUMBER"]})["writes"]] == ["1723"]
    # ô kéo đi thì đường chân chữ đi theo
    moved = fill.analyze(zones, rows, 1, {"issueNumber": "5", "boxes": {"NUMBER": [28.5, 20.0, 32.8, 22.0]}})
    w = moved["writes"][0]
    assert w["box"] == [28.5, 20.0, 32.8, 22.0] and round(w["baseline"] - 20.0, 2) == round(16.4 - 14.85, 2), w


def test_model_slots() -> None:
    """Bản scan (OCR không có toạ độ từng chữ): model khoanh ô ngày, tháng, năm, địa danh (issue #54) thì khoảng ngang lấy
    theo ô model; OCR đọc hỏng cả dòng thì dựng ô từ model; năm in dở giữ phần "20" đã in."""
    zones = [{"page": 1, "kind": "DATE", "box": [66.0, 15.0, 80.0, 16.8], "confidence": 0.9}]
    slots = [{"page": 1, "kind": k, "box": b, "confidence": 0.9, "slot": True} for k, b in
             (("PLACE", [57.2, 15.0, 63.0, 16.8]), ("DAY", [68.4, 15.0, 71.8, 16.8]), ("MONTH", [77.2, 15.0, 80.6, 16.8]),
              ("YEAR", [85.2, 15.0, 89.4, 16.8]))]
    ocr = row("Hà Nội, ngày … tháng … năm 20…", (57.0, 15.0, 89.0, 16.8), 16.4)
    out = fill.analyze(zones + slots, [ocr], 1, {"day": 5, "month": 3, "year": 2026})
    got = out["date"]["slots"]
    assert got["DAY"]["box"][0] == 68.4 and got["DAY"]["box"][2] == 71.8, got["DAY"]
    assert got["MONTH"]["box"][0] == 77.2 and got["PLACE"]["box"][2] == 63.0
    assert got["YEAR"]["prefix"] == "20" and got["YEAR"]["box"][0] > 85.2, got["YEAR"]
    assert [w["text"] for w in out["writes"]] == ["05", "3", "26"], out["writes"]
    # OCR không đọc ra dòng ngày: ô dựng thẳng từ model, vẫn ghi đủ ngày, tháng, năm
    blind = fill.analyze(zones + slots, [], 1, {"day": 5, "month": 3, "year": 2026})
    assert blind["date"]["source"] == "model", blind["date"]
    assert [w["key"] for w in blind["writes"]] == ["DAY", "MONTH", "YEAR"], blind["writes"]
    assert blind["date"]["slots"]["DAY"]["box"][:3:2] == [68.4, 71.8]
    # trang PDF có lớp chữ: giữ toạ độ ký tự, không lấy ô model
    words = [Word(w.text, w.box, [(w.box[0] + (w.box[2] - w.box[0]) * i / len(w.text),
                                   w.box[0] + (w.box[2] - w.box[0]) * (i + 1) / len(w.text)) for i in range(len(w.text))])
             for w in BLANK_DATE.words]
    layer = Row(BLANK_DATE.text, BLANK_DATE.box, words, baseline=BLANK_DATE.baseline)
    text = fill.analyze(zones + slots, [layer], 1, {"day": 5, "month": 3, "year": 2026})
    assert text["date"]["slots"]["DAY"]["box"][0] != 68.4


def test_line_mode() -> None:
    out = fill.analyze([], [], 1, {"issueNumber": "7", "symbol": "UBND", "day": 15, "month": 12, "year": 2026,
                                   "place": "Hà Nội"})
    assert out["number"]["line"] and out["date"]["line"] and out["number"]["source"] == "default"
    assert [w["text"] for w in out["writes"]] == ["Số: 07/UBND", "Hà Nội, ngày 15 tháng 12 năm 2026"]
    # cả dòng đặt ở chỗ mặc định mà đè lên chữ thì dời tới chỗ giấy trắng gần nhất
    title = Row("CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", [50, 12.5, 90, 14])
    moved = fill.analyze([], [title], 1, {})["date"]["slots"]["DATE_LINE"]["box"]
    assert fill.overlap_hint(moved, [title]) is None and moved != fill.defaults()["line"]["DATE"], moved
    # người dùng kéo cả dòng đè lên chữ thì nhắc
    hit = fill.analyze([], [title], 1, {"boxes": {"DATE_LINE": [50, 12.5, 90, 14]}})
    assert has(hit["date"]["hints"], "kéo tới chỗ trống")


def test_number_hints() -> None:
    assert not fill.number_hints(row("Số: /QĐ-UBND"), "Quyết định")
    assert has(fill.number_hints(row("SỐ: /QĐ-UBND"), None), 'Chữ "Số"')
    assert has(fill.number_hints(row("Số /QĐ-UBND"), None), "hai chấm")
    assert has(fill.number_hints(row("Số: 12 QĐ-UBND"), None), 'dấu "/"')
    assert has(fill.number_hints(row("Số: /qđ-ubnd"), None), "in hoa")
    assert not fill.number_hints(row("Số: 1722/QĐ-TTg"), None), "TTg là chữ viết tắt chuẩn"
    assert not fill.number_hints(row("Số: /QĐ -TĐC"), None), "dấu cách quanh gạch nối do ghép mẩu chữ"
    assert has(fill.number_hints(row("Số: /QĐ UBND"), None), "gạch nối")
    assert has(fill.number_hints(row("Số: /BC-UBND"), "Quyết định"), "chưa khớp loại")
    assert not fill.number_hints(row("Số: ...../BC-......"), None), "ký hiệu in dở là chỗ ghi, không phải lỗi"


def test_date_hints() -> None:
    assert not fill.date_hints(row("Hà Nội, ngày … tháng … năm 2026"), 2026)
    assert not fill.date_hints(row("…….., ngày … tháng … năm 20…"), 2026), "chỗ trống là chỗ ghi, không phải lỗi"
    assert has(fill.date_hints(row("hà Nội, ngày … tháng … năm 2026"), None), "hoa chữ cái đầu")
    assert has(fill.date_hints(row("Hà Nội ngày … tháng … năm 2026"), None), "dấu phẩy")
    assert has(fill.date_hints(row("Hà Nội, ngày … tháng … năm 2025"), 2026), "khác năm")
    assert has(fill.date_hints(row("Hà Nội, 5/8/2026"), None), "viết đủ chữ")
    assert has(fill.date_hints(row("Hà Nội, ngày 5 tháng 8 năm 2026"), None), "Ngày dưới 10")
    assert has(fill.date_hints(row("Hà Nội, ngày 15 tháng 2 năm 2026"), None), "Tháng 1, 2")


def main() -> None:
    tests = [v for k, v in globals().items() if k.startswith("test_")]
    for test in tests:
        test()
    print(f"{len(tests)} nhóm test đều qua")


if __name__ == "__main__":
    main()
