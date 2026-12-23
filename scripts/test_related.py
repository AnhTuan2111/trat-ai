"""Test cho phần chọn ứng viên của trat-related (issue #62): ngưỡng, tối đa 5 gợi ý, thứ tự theo điểm, loại quan hệ
theo chữ đứng trước số ký hiệu, lý do không quá 160 ký tự. Điểm giả lập, không cần model hay dữ liệu ở máy.
Chạy: python -m scripts.test_related
"""
from trat.relatedmodel import MAX_ITEMS, choose, link_type


def candidate(i: int, symbol: str = "") -> dict:
    return {"id": f"id-{i}", "symbolNumber": symbol, "abstract": f"Trích yếu {i}", "org": "Bộ Tài chính"}


def test_threshold_and_order() -> None:
    cands = [candidate(i) for i in range(4)]
    items = choose({"abstract": "Văn bản đang xem"}, cands, [0.2, 0.95, 0.8, 0.7], 0.75)
    assert [x["id"] for x in items] == ["id-1", "id-2"], items
    assert all(x["linkType"] == "RELATED" for x in items)
    assert items[0]["confidence"] == 0.95


def test_at_most_five() -> None:
    cands = [candidate(i) for i in range(12)]
    items = choose({"abstract": "x"}, cands, [0.99] * 12, 0.5)
    assert len(items) == MAX_ITEMS


def test_nothing_above_threshold() -> None:
    assert choose({"abstract": "x"}, [candidate(1)], [0.1], 0.5) == []


def test_link_types() -> None:
    text = ("Căn cứ Thông tư số 12/2026/TT-BTC; thay thế Quyết định số 45/2025/QĐ-UBND; sửa đổi, bổ sung Nghị định "
            "số 99/2013/NĐ-CP; trả lời Công văn số 123/BTC-PTHT")
    assert link_type(text, "12/2026/TT-BTC") == ("BASIS", "căn cứ")
    assert link_type(text, "45/2025/QĐ-UBND") == ("REPLACE", "thay thế")
    assert link_type(text, "99/2013/NĐ-CP")[0] == "AMEND"
    assert link_type(text, "123/btc-ptht") == ("REPLY", "trả lời")
    assert link_type(text, "77/2020/TT-BYT") == ("RELATED", None)
    assert link_type(text, "") == ("RELATED", None)


def test_reason() -> None:
    doc = {"abstract": "V/v trả lời Công văn số 5/UBND-VP", "text": ""}
    items = choose(doc, [candidate(1, "5/UBND-VP"), candidate(2)], [0.9, 0.8], 0.5)
    assert items[0]["linkType"] == "REPLY" and "5/UBND-VP" in items[0]["reason"], items
    assert "0,80" in items[1]["reason"], items
    assert all(len(x["reason"]) <= 160 for x in items)


def test_awards() -> None:
    from trat.relatedmodel import choose
    doc = {"abstract": "Về việc tặng Bằng khen của Thủ tướng Chính phủ", "text": "Căn cứ Quyết định số 12/QĐ-TTg"}
    same = [{"id": "1", "symbolNumber": "99/QĐ-TTg", "abstract": "Về việc tặng Bằng khen của Thủ tướng Chính phủ"},
            {"id": "2", "symbolNumber": "12/QĐ-TTg", "abstract": "Về việc tặng Bằng khen của Thủ tướng Chính phủ"},
            {"id": "3", "symbolNumber": "5/KH-BNV", "abstract": "Kế hoạch tổng kết phong trào thi đua năm 2026"}]
    assert [x["id"] for x in choose(doc, same, [0.99, 0.98, 0.9], 0.5)] == ["2", "3"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
