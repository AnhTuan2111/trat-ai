"""Test cho trat/route.py (issue #64): câu ghép từ văn bản và ứng viên, thứ tự và vai trò các mục trả về, độ tin cậy
khi ứng viên không có chức năng nhiệm vụ, lịch sử chủ trì trong lời giải thích. Điểm giả lập nên không cần model.
Chạy: python -m scripts.test_route
"""
from trat.route import candidate_text, choose, doc_text


def test_texts() -> None:
    assert doc_text({"docType": "Thông tư", "issuingOrg": "Bộ Tài chính", "abstract": "Hướng dẫn hoàn thuế"}) == \
        "Thông tư của Bộ Tài chính: Hướng dẫn hoàn thuế"
    assert doc_text({"abstract": "Hướng dẫn hoàn thuế"}) == "Hướng dẫn hoàn thuế"
    assert doc_text({}) == ""
    assert candidate_text({"name": "Lê An", "title": "Chuyên viên", "unit": "Phòng Pháp chế", "duties": "Hợp đồng"}) == \
        "Lê An, Chuyên viên, Phòng Pháp chế: Hợp đồng"
    assert candidate_text({"name": "Văn phòng"}) == "Văn phòng"


def test_choose() -> None:
    candidates = [{"id": "a", "name": "A", "duties": "x"}, {"id": "b", "name": "B", "duties": "y"},
                  {"id": "c", "name": "C"}, {"id": "d", "name": "D", "duties": "z"}]
    items = choose(candidates, [0.1, 0.6, 0.25, 0.05], [{"id": "b", "count": 4}])
    assert [i["id"] for i in items] == ["b", "c", "a"], items
    assert [i["role"] for i in items] == ["PRIMARY", "COORDINATE", "COORDINATE"], items
    assert "đã chủ trì 4 văn bản" in items[0]["reason"] and items[0]["confidence"] == 0.6, items
    assert items[1]["reason"].startswith("Tên khớp"), items
    assert choose(candidates[2:3], [0.9], None)[0]["confidence"] == 0.5
    assert all(len(i["reason"]) <= 160 for i in items)
    assert "trong 80 ứng viên" in choose(candidates, [0.1, 0.6, 0.25, 0.05], None, 80)[0]["reason"]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
