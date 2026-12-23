"""Test cho trat/search.py (issue #63): ngày tương đối qua mốc tháng, quý, năm; loại sổ văn bản; tên cơ quan và người
ký giữ nguyên cách viết; bộ lọc ngoài danh sách tiêu chí không trả; câu không dấu. Không cần model hay dữ liệu ở máy.
Chạy: python -m scripts.test_search
"""
from datetime import date

from trat.search import parse

CRITERIA = [
    {"key": "org", "type": "ORG"},
    {"key": "unit", "type": "CATALOG", "values": ["Văn phòng", "Phòng Kế hoạch - Tài chính", "Phòng Tín dụng"]},
    {"key": "docType", "type": "CATALOG", "values": ["Công văn", "Quyết định", "Kế hoạch", "Tờ trình"]},
    {"key": "urgency", "type": "CATALOG", "values": ["Thường", "Khẩn", "Thượng khẩn", "Hỏa tốc"]},
    {"key": "symbolNumber", "type": "TEXT"},
    {"key": "signer", "type": "PERSON"},
    {"key": "date", "type": "DATE"},
]


def filters(result: dict) -> dict:
    return {f["key"]: f["value"] for f in result["filters"]}


def test_relative_dates_across_year() -> None:
    jan = date(2027, 1, 3)  # Chủ nhật
    assert filters(parse("văn bản đến tháng trước", jan, CRITERIA)) == {"date_gte": "2026-12-01", "date_lte": "2026-12-31"}
    assert filters(parse("văn bản đến tuần trước", jan, CRITERIA)) == {"date_gte": "2026-12-21", "date_lte": "2026-12-27"}
    assert filters(parse("văn bản đi năm ngoái", jan, CRITERIA)) == {"date_gte": "2026-01-01", "date_lte": "2026-12-31"}
    assert filters(parse("văn bản đến quý 4/2026", jan, CRITERIA)) == {"date_gte": "2026-10-01", "date_lte": "2026-12-31"}
    assert filters(parse("công văn đi trước ngày 1/3", jan, CRITERIA))["date_lte"] == "2027-02-28"


def test_kind_and_org() -> None:
    today = date(2026, 12, 20)
    r = parse("công văn đến của Bộ Kế hoạch và Đầu tư về vốn ODA", today, CRITERIA)
    assert r["kind"] == "incoming" and filters(r)["org"] == "Bộ Kế hoạch và Đầu tư", r
    assert r["keywords"] == "vốn ODA", r
    r = parse("văn bản gửi Công ty Cổ phần Viễn thông FPT", today, CRITERIA)
    assert r["kind"] == "outgoing" and filters(r)["org"] == "Công ty Cổ phần Viễn thông FPT", r
    assert parse("kế hoạch nội bộ về đào tạo", today, CRITERIA)["kind"] == "internal"
    assert parse("kế hoạch kiểm tra nội bộ", today, CRITERIA)["kind"] is None


def test_signer_symbol_unit() -> None:
    today = date(2026, 12, 20)
    r = parse("tờ trình phòng kế hoạch tài chính do phó giám đốc Lê Minh Tuấn ký", today, CRITERIA)
    assert filters(r) == {"docType": "Tờ trình", "unit": "Phòng Kế hoạch - Tài chính", "signer": "Lê Minh Tuấn"}, r
    r = parse("tìm văn bản số 7499/VPCP-V.I", today, CRITERIA)
    assert filters(r) == {"symbolNumber": "7499/VPCP-V.I"} and r["keywords"] is None, r


def test_full_text_and_plain() -> None:
    today = date(2026, 12, 20)
    r = parse("văn bản nhắc đến Luật Đất đai", today, CRITERIA)
    assert r["fullText"] and r["keywords"] == "Luật Đất đai" and r["kind"] is None, r
    r = parse("cong van den tu bo tai chinh thang 11", today, CRITERIA)
    assert r["kind"] == "incoming" and filters(r)["org"] == "bo tai chinh", r
    r = parse("văn bản nào nói về phòng chống rửa tiền", today, CRITERIA)
    assert r["fullText"] and r["keywords"] == "phòng chống rửa tiền", r
    r = parse("công văn đến của Cục Thuế Hà Nội về hoàn thuế", today, CRITERIA)
    assert not r["fullText"], r  # "Hà Nội về" không phải "nói về"
    r = parse("công văn về quyết toán ngân sách", today, CRITERIA)
    assert r["keywords"] == "quyết toán ngân sách", r  # "sách" cuối câu là chữ thật
    r = parse("cho tôi danh sách công văn về tiền lương", today, CRITERIA)
    assert r["keywords"] == "tiền lương", r


def test_only_allowed_criteria() -> None:
    r = parse("công văn đến hỏa tốc tháng này", date(2026, 12, 20), [{"key": "docType", "values": ["Công văn"]}])
    assert set(filters(r)) == {"docType"}, r


def test_typed_the_way_people_type() -> None:
    today = date(2026, 12, 24)  # thứ Năm
    got = lambda q: filters(parse(q, today, CRITERIA))
    assert got("cv của btc quý trước") == {"docType": "Công văn", "org": "Bộ Tài chính", "date_gte": "2026-07-01",
                                           "date_lte": "2026-09-30"}
    assert got("ttr phòng khtc") == {"docType": "Tờ trình", "unit": "Phòng Kế hoạch - Tài chính"}
    assert got("công văn đến tháng 10 năm ngoái")["date_lte"] == "2025-10-31"
    assert got("công văn đi từ 1/10 đến nay") == {"docType": "Công văn", "date_gte": "2026-10-01", "date_lte": "2026-12-24"}
    assert got("quyết định 9 tháng đầu năm 2025")["date_lte"] == "2025-09-30"
    assert got("công văn số 8123")["symbolNumber"] == "8123"
    assert "symbolNumber" not in got("công văn 3 ngày qua"), got("công văn 3 ngày qua")
    r = parse("kế hoạch thực hiện chỉ thị 05", today, CRITERIA)
    assert "symbolNumber" not in filters(r) and r["keywords"] == "thực hiện chỉ thị 05", r


def test_two_values_and_names() -> None:
    today = date(2026, 12, 24)
    r = parse("văn bản đến từ bộ tư pháp và bộ nội vụ về sáp nhập", today, CRITERIA)
    assert [f["value"] for f in r["filters"]] == ["bộ tư pháp", "bộ nội vụ"], r
    r = parse("văn bản khẩn và hỏa tốc đến hôm nay", today, CRITERIA)
    assert r["kind"] == "incoming" and [f["value"] for f in r["filters"]][:2] == ["Khẩn", "Hỏa tốc"], r
    assert filters(parse("công văn đến của Bộ Giáo dục và Đào tạo", today, CRITERIA))["org"] == "Bộ Giáo dục và Đào tạo"
    assert filters(parse("văn bản đến từ Vietcombank", today, CRITERIA))["org"] == "Vietcombank"
    # tên phòng, chữ "bổ" nằm trong nội dung, không phải nơi soạn hay cơ quan
    r = parse("quyết định bổ nhiệm trưởng phòng tín dụng", today, CRITERIA)
    assert filters(r) == {"docType": "Quyết định"} and r["keywords"] == "bổ nhiệm trưởng phòng tín dụng", r


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
