"""Test cho luật chức vụ người ký trong trat/heading.py: nắn chữ OCR nhiễu về chức vụ gần nhất mà không cắt chữ thật.
Các chuỗi đầu vào lấy từ kết quả trat-extract trên golden dataset (khối ký của bản scan).
Chạy: python -m scripts.test_heading
"""
from trat.heading import clean_title, fix_abstract, signer_title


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

if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
