"""Test cho luật chức vụ người ký trong trat/heading.py: nắn chữ OCR nhiễu về chức vụ gần nhất mà không cắt chữ thật.
Các chuỗi đầu vào lấy từ kết quả trat-extract trên golden dataset (khối ký của bản scan).
Chạy: python -m scripts.test_heading
"""
from trat.heading import clean_title, fix_abstract, org_from_symbol, signer_title, strip_stamp


def test_clean_title() -> None:
    cases = {
        "CHỦ TỊCH CHỦ TỊCH": "CHỦ TỊCH",
        "PHÓ THỦ TƯƠNG": "PHÓ THỦ TƯỚNG",
        "BỘ TRƯỞNG NCH TH": "BỘ TRƯỞNG",
        "TH TRƯỞNG": "THỨ TRƯỞNG",
        "THÓ THỦ TƯỚNG": "PHÓ THỦ TƯỚNG",
        "ÔNG HPHÓ THỦ TƯỚNG": "PHÓ THỦ TƯỚNG",
        "HH CHỦ NHIỆM": "PHÓ CHỦ NHIỆM",  # mẩu đọc sai đứng trước chức vụ thường là chữ "PHÓ"
        "RHO THỦ TƯỚNG": "PHÓ THỦ TƯỚNG",
        "PHÓ TỔNG THANH TRA": "PHÓ TỔNG THANH TRA",
        "PHÓ CHỦ TỊCH THƯỜNG TRỰC": "PHÓ CHỦ TỊCH THƯỜNG TRỰC",
        "BỘ TRƯỞNG, CHỦ NHIỆM ỦY BAN DÂN TỘC": "BỘ TRƯỞNG, CHỦ NHIỆM ỦY BAN DÂN TỘC",
        "GIÁM ĐỐC SỞ TƯ PHÁP": "GIÁM ĐỐC SỞ TƯ PHÁP",
        "CHÁNH THANH TRA TỈNH": "CHÁNH THANH TRA TỈNH",
    }
    for raw, want in cases.items():
        assert clean_title(raw) == want, (raw, clean_title(raw))


def test_signer_title() -> None:
    text = "Nơi nhận: | KT. THỦ TƯỚNG\n- Như trên; | THÓ THỦ TƯỚNG\n- Lưu: VT. |\nTrần Hồng Hà"
    assert signer_title(text, "Trần Hồng Hà") == "PHÓ THỦ TƯỚNG", signer_title(text, "Trần Hồng Hà")


def test_fix_abstract() -> None:
    text = "QUYẾT ĐỊNH\nQuy định việc lập dự toán, quản lý, sử dụng kinh phí\ncông tác cải cách hành chính\nBỘ TRƯỞNG"
    got = fix_abstract(text, "định việc lập dự toán, quản lý, sử dụng kinh phí công tác cải cách hành chính")
    assert got == "Quy định việc lập dự toán, quản lý, sử dụng kinh phí công tác cải cách hành chính", got
    assert fix_abstract("V/v thực hiện chính sách\nKính gửi: Bộ A", "V/v thực hiện chính sách") == "V/v thực hiện chính sách"
    assert fix_abstract("không có", "về việc gì đó khác hẳn") == "về việc gì đó khác hẳn"

def test_strip_stamp() -> None:
    text = ("Số: 421/QĐ-TTg | Hà Nội, ngày 08 tháng 3 năm 2013\nCỔNG THÔNG TIN ĐIỆN TỬ CHÍNH PHỦ | QUYẾT ĐỊNH\n"
            "ĐẾN Số: 1947; Ngày: 11/3... Tặng Cờ thi đua của Chính phủ\nTTĐT\n"
            "ĐẾN Số: 88515 Ngày: 14/5 Quy định chi tiết một số điều NGHỊ ĐỊNH")
    assert strip_stamp(text) == ("Số: 421/QĐ-TTg | Hà Nội, ngày 08 tháng 3 năm 2013\nQUYẾT ĐỊNH\n"
                                 "Tặng Cờ thi đua của Chính phủ\nNGHỊ ĐỊNH\nQuy định chi tiết một số điều"), strip_stamp(text)


def test_org_from_symbol() -> None:
    assert org_from_symbol("13/VBHN-BQP") == "BỘ QUỐC PHÒNG"
    assert org_from_symbol("32/2026/NĐ-CP") == "CHÍNH PHỦ"
    assert org_from_symbol("24/2026/QH16") == "QUỐC HỘI"
    assert org_from_symbol("12/QĐ-UBND") is None  # UBND tỉnh nào thì phần viết tắt không nói: không đoán
    assert org_from_symbol("15/2026/TT-NHNN") == "NGÂN HÀNG NHÀ NƯỚC VIỆT NAM"
    assert org_from_symbol(None) is None
    assert strip_stamp("GỔNG THÔNG TIN ĐIỆN TỬ CHÍNH PHỦ\nNGHỊ ĐỊNH") == "NGHỊ ĐỊNH"


def test_to_date() -> None:
    from trat.docmodel import to_date
    assert to_date("ngày 03 tháng ..6 năm 2013") == "03-06-2013"  # chấm dẫn của ô viết tay
    assert to_date("ngày 1 tháng 13 năm 2020") == ""  # tháng vô lý thì bỏ, đừng trả ngày sai


def test_abstract_by_rule() -> None:
    from trat.heading import abstract_by_rule
    letter = ("Số: 90/TTg-KTN\nV/v bồi thường, hỗ trợ đất ven hồ Hà Nội, ngày 21 tháng 6 năm 2026\ncông trình thủy điện An Hòa-\nKim Sơn\n"
              "ĐẾN Số: 51 Ngày: 24/6..... Kính gửi:\n- Bộ Tư pháp;")
    assert abstract_by_rule(letter) == "V/v bồi thường, hỗ trợ đất ven hồ công trình thủy điện An Hòa-Kim Sơn", abstract_by_rule(letter)
    decision = "Số: 20/QĐ-TTg | Hà Nội, ngày 13 tháng 9 năm 2026\nQUYẾT ĐỊNH\nVề việc phê duyệt Phương án cắt giảm\nthủ tục hành chính\nTHỦ TƯỚNG CHÍNH PHỦ\nCăn cứ Luật Tổ chức Chính phủ;"
    assert abstract_by_rule(decision) == "Về việc phê duyệt Phương án cắt giảm thủ tục hành chính"
    body = "Số: 89/VPCP-PL\nV/v Báo cáo tình hình triển khai\ntổng rà soát hệ thống\n19 Xét kiến nghị của Bộ Tư pháp tại Tờ trình Kính gửi: Bộ trưởng"
    assert abstract_by_rule(body) == "V/v Báo cáo tình hình triển khai tổng rà soát hệ thống"  # số trang lẫn vào đầu dòng thân văn bản
    assert abstract_by_rule("Danh sách đại biểu dự họp\n1. Nguyễn Văn A") is None


def test_complete_abstract() -> None:
    from trat.heading import complete_abstract
    read = "Về việc phê duyệt Quy hoạch chung đô thị mới"
    assert complete_abstract("", read) == complete_abstract("V", read) == read
    assert complete_abstract("LUẬT CÔNG ĐOÀN", "Luật Công đoàn số 50/2024/QH15 ngày 27 tháng 11 năm 2024") == "LUẬT CÔNG ĐOÀN"
    assert complete_abstract("về việc phê duyệt Quy hoạch chung", read) == "về việc phê duyệt Quy hoạch chung đô thị mới"
    assert complete_abstract("phê duyệt Quy hoạch chung đô thị mới", read) == read
    have = "Quy định việc lập dự toán kinh phí"
    assert complete_abstract(have, "Giờ C.Ngày 27/3 " + have) == have  # chữ của dấu đến
    assert complete_abstract(have, have + " 19 Xét kiến nghị của Bộ Tư pháp") == complete_abstract(have, have + " Bảo đảm cung ứng điện") == have
    assert complete_abstract(have, None) == have


def test_signer_block() -> None:
    from trat.heading import signer_title, whole_name
    assert signer_title("- Nơi nhận: | TM. ỦY BAN THƯỜNG VỤ QUỐC HỘI CHỦ TỊCH\n- Lưu: VT; | X Trần Văn An", "Trần Văn An") == "CHỦ TỊCH"
    assert signer_title("KT. BỘ TRƯỞNG THỨ TRƯỞNG\nTrần Văn An", "Trần Văn An") == "THỨ TRƯỞNG"
    assert signer_title("KT. BỘ TRƯỞNG\nTrần Văn An", "Trần Văn An") == "THỨ TRƯỞNG"
    assert signer_title("Nơi nhận: | BỘ TRƯỞNG Nghịth\n- Lưu: VT; | Trần Văn An", "Trần Văn An") == "BỘ TRƯỞNG"
    assert signer_title("NAM\nBỘ TRƯỞNG\nTrần Văn An", "Trần Văn An") == "BỘ TRƯỞNG"
    assert signer_title("QUYỀN BỘ TRƯỞNG\nTrần Văn An", "Trần Văn An") == "QUYỀN BỘ TRƯỞNG"
    assert whole_name("- Lưu: VT;\nVương Bình An", "An") == "Vương Bình An"
    assert whole_name("- Lưu: VT; | Thượng tướng Võ Văn An", "Võ Văn An") == "Thượng tướng Võ Văn An"
    assert whole_name("Ông Võ Văn An, Giám đốc", "Văn An") == "Văn An"


def test_deputy_title() -> None:
    from trat.heading import signer_title
    block = "Nơi nhận: | KT. BỘ TRƯỞNG\n- Như trên;\nCH\n- Lưu: VT. | Nguyễn Văn An"
    assert signer_title(block, "Nguyễn Văn An") == "THỨ TRƯỞNG"  # dấu che mất dòng chức vụ


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
