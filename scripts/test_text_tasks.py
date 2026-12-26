"""Test cho trat/summary.py, trat/draft.py, trat/retention.py: luật tách việc và thời hạn, câu mở, cắt độ dài, dọn ô
trống của bản nháp, đọc JSON bị cắt, chọn mục thời hạn lưu trữ với điểm giả lập. Không cần model.
Chạy: python -m scripts.test_text_tasks
"""
import json

from trat import draft, retention, summary

LETTER = """VĂN PHÒNG CHÍNH PHỦ
Số: 1234/VPCP-CN
Hà Nội, ngày 20 tháng 8 năm 2026
Kính gửi: Các Bộ: Xây dựng, Tài chính, Công an.
Xét báo cáo của Bộ Xây dựng tại văn bản số 80/BXD-VT ngày 17 tháng 8 năm 2026 về sự cố chuyến bay, Phó Thủ tướng
Chính phủ có ý kiến như sau:
1. Bộ Xây dựng chủ trì, phối hợp với Bộ Tài chính rà soát toàn diện quy trình khai thác, bảo dưỡng tàu bay, báo cáo
Thủ tướng Chính phủ trước ngày 15 tháng 9 năm 2026.
2. Bộ Công an theo chức năng, nhiệm vụ được giao, phối hợp với Bộ Xây dựng xác minh thông tin cần thiết phục vụ bảo đảm
an ninh hàng không.
3. Ghi nhận và đánh giá cao Bộ Xây dựng đã chủ động thực hiện các biện pháp xử lý ban đầu, báo cáo kịp thời sự cố.
Văn phòng Chính phủ thông báo để các Bộ biết, thực hiện./.
Nơi nhận:
- Như trên;
- Lưu: VT."""


def test_clean_and_actions() -> None:
    text = summary.clean(LETTER)
    assert "Nơi nhận" not in text and "Lưu: VT" not in text
    assert "bảo dưỡng tàu bay, báo cáo Thủ tướng" in text  # dòng bị ngắt được nối lại
    found = summary.actions(text)
    assert [a["deadline"] for a in found] == ["2026-09-15", None], found
    assert found[0]["who"] == "Bộ Xây dựng" and found[1]["who"].startswith("Bộ Công an"), found
    assert not any("Ghi nhận" in a["text"] for a in found)  # lời khen không phải việc
    assert summary.deadlines("có hiệu lực trước ngày 01 tháng 10 năm 2026", 2026) == []
    assert summary.deadlines("báo cáo trước 11 giờ ngày 24 tháng 8 năm 2026", 2026) == ["2026-08-24"]
    assert summary.deadlines("gửi trước ngày 10 tháng 11", 2026) == ["2026-11-10"]
    assert summary.deadlines("chậm nhất ngày 31/12/2026", None) == ["2026-12-31"]


def test_opening_and_fit() -> None:
    doc = {"docType": "Công văn", "symbolNumber": "1234/VPCP-CN", "documentDate": "2026-08-20",
           "issuingOrg": "Văn phòng Chính phủ", "abstract": "V/v tăng cường an toàn hàng không", "text": LETTER}
    head = summary.opening(doc)
    assert head == "Công văn số 1234/VPCP-CN ngày 20/08/2026 của Văn phòng Chính phủ về tăng cường an toàn hàng không."
    assert summary.show_date("22-09-2026") == "22/09/2026"
    out = summary.fit(head, "Công văn số 1234/VPCP-CN của Văn phòng Chính phủ về tăng cường an toàn hàng không. "
                            "Bộ Xây dựng rà soát quy trình khai thác.")
    assert out == head + " Bộ Xây dựng rà soát quy trình khai thác.", out  # câu nhắc lại câu mở bị bỏ
    assert len(summary.fit(head, "Câu dài. " * 200)) <= summary.SUMMARY_MAX
    res = summary.finish(doc, {"summary": "Bộ Xây dựng rà soát.", "keyPoints": [", ", "Bộ Xây dựng rà soát quy trình."]})
    assert res["keyPoints"] == ["Bộ Xây dựng rà soát quy trình."], res
    assert res["actions"][0] == {"text": "Bộ Xây dựng chủ trì, phối hợp với Bộ Tài chính rà soát toàn diện quy trình "
                                         "khai thác, bảo dưỡng tàu bay, báo cáo Thủ tướng Chính phủ trước ngày 15 tháng "
                                         "9 năm 2026", "deadline": "2026-09-15"}, res["actions"][0]
    assert summary.finish(doc, None)["summary"] == head
    assert summary.request({"text": "ngắn"}) is None


def test_org_case() -> None:
    cases = {"THỦ TƯỚNG CHÍNH PHỦ": "Thủ tướng Chính phủ", "BỘ XÂY DỰNG": "Bộ Xây dựng", "NGÂN HÀNG NHÀ NƯỚC VIỆT NAM": "Ngân hàng Nhà nước Việt Nam",
             "ỦY BAN NHÂN DÂN TỈNH HƯNG YÊN": "Ủy ban nhân dân tỉnh Hưng Yên", "UBND": "UBND", "UBND TỈNH NGHỆ AN": "UBND tỉnh Nghệ An", "Bộ Tài chính": "Bộ Tài chính",
             "VĂN PHÒNG CHÍNH PHỦ": "Văn phòng Chính phủ", "ỦY BAN NHÂN DÂN PHƯỜNG HỒNG HÀ": "Ủy ban nhân dân phường Hồng Hà"}
    for name, want in cases.items():
        assert summary.org_case(name) == want, summary.org_case(name)


def test_draft() -> None:
    # không có ý chính thì model viết cả bài theo trích yếu và văn bản tham khảo
    data = {"docType": "Công văn", "abstract": "V/v hoàn thiện Kế hoạch trước ngày 24/11/2026", "orgName": "Văn phòng Chính phủ",
            "purpose": "", "length": "FULL",
            "references": [{"symbolNumber": "1/VPCP", "abstract": "x", "text": "Kính gửi: Bộ A.\nXét đề nghị.\nNơi nhận:\n- Lưu"}]}
    body = draft.request(data)
    assert body["max_tokens"] == draft.MAX_TOKENS["FULL"]
    assert "Xét đề nghị." in body["messages"][0]["content"] and "Lưu" not in body["messages"][0]["content"]
    assert draft.tidy("Trước ngày [24/11/2026], báo cáo [số liệu].", data) == "Trước ngày 24/11/2026, báo cáo [số liệu]."
    tidy = draft.tidy("Trình trước ngày [ngày cụ thể, ví dụ: 24/11/2026].\n\n[Tên người soạn] đề nghị.\n\n[số liệu]\n\n"
                      "[cơ quan soạn thảo] đề nghị Bộ báo cáo trước [ngày, ví dụ: 01/01/2027].", data)
    assert tidy == ("Trình trước ngày 24/11/2026.\n\nVăn phòng Chính phủ đề nghị Bộ báo cáo trước "
                    "[ngày, ví dụ: 01/01/2027]."), tidy
    cut = draft.finish(data, '{"outline": ["Căn cứ", "Nội dung"], "body": "Căn cứ đề nghị. Bộ hoàn thiện kế ho')
    assert cut == {"outline": ["Căn cứ", "Nội dung"], "body": "Căn cứ đề nghị."}, cut
    assert draft.request({"length": "SHORT"}) is None


PERIODS = [
    {"id": "1.1", "group": "Hồ sơ, tài liệu chung ngành Ngân hàng",
     "name": "Tập văn bản gửi chung đến cơ quan, đơn vị, tổ chức: Chủ trương, đường lối của Đảng và pháp luật của Nhà nước."},
    {"id": "1.2", "group": "Hồ sơ, tài liệu chung ngành Ngân hàng",
     "name": "Tập văn bản gửi chung đến cơ quan, đơn vị, tổ chức: Gửi để biết."},
    {"id": "24.1", "group": "Hồ sơ, tài liệu chung ngành Ngân hàng",
     "name": "Công văn trao đổi công tác chuyên môn, nghiệp vụ: Của Ngân hàng Nhà nước."},
    {"id": "24.3", "group": "Hồ sơ, tài liệu chung ngành Ngân hàng",
     "name": "Công văn trao đổi công tác chuyên môn, nghiệp vụ: Của các cơ quan, tổ chức gửi đến Ngân hàng Nhà nước."},
    {"id": "62", "group": "Hồ sơ, tài liệu về tín dụng", "name": "Hồ sơ về giới hạn cấp tín dụng."},
]


def test_retention() -> None:
    credit = {"docType": "Thông tư", "issuingOrg": "Ngân hàng Nhà nước Việt Nam",
              "abstract": "Sửa đổi, bổ sung một số điều của Thông tư số 22/2019/TT-NHNN quy định giới hạn cấp tín dụng"}
    assert retention.query(credit) == "quy định giới hạn cấp tín dụng"
    assert retention.choose(credit, PERIODS, [0, 0, 0, 0, 0.9])["id"] == "62"
    assert retention.choose(credit, PERIODS, [0, 0, 0, 0, 0.1])["id"] == "1.1"  # điểm thấp thì theo hình thức
    letter = {"docType": "Công văn", "issuingOrg": "Bộ Tài chính", "abstract": "V/v xin ý kiến dự thảo"}
    assert retention.choose(letter, PERIODS, [0, 0, 0, 0, 0.1])["id"] == "24.3"
    letter["issuingOrg"] = "Ngân hàng Nhà nước Việt Nam"
    assert retention.choose(letter, PERIODS, None)["id"] == "24.1"
    assert retention.choose({"docType": "Tờ trình"}, PERIODS[4:], [0.1])["id"] is None


def test_deadline_phrases() -> None:
    from trat import summary
    head = "Hà Nội, ngày 16 tháng 5 năm 2026\nPhó Thủ tướng có ý kiến như sau:\n"
    got = lambda body: [(a["who"], a["deadline"]) for a in summary.actions(head + body)]
    assert got("1. Bộ Tài chính tổng hợp ý kiến các bộ, hoàn thành trong ngày 20 tháng 5 năm 2026.") == [("Bộ Tài chính", "2026-05-20")]
    assert got("1. Bộ Tài chính hoàn thiện hồ sơ, gửi Bộ Tư pháp chậm nhất vào ngày 23/5/2026.") == [("Bộ Tài chính", "2026-05-23")]
    assert got("1. Bộ Y tế tổ chức chuyển quà tới người dân, xong trước ngày Quốc khánh 02/9/2026.") == [("Bộ Y tế", "2026-09-02")]
    # ngày của sự kiện không phải thời hạn
    assert got("1. Bộ Công Thương chỉ đạo chuẩn bị gian hàng cho hội chợ diễn ra trong ngày 20 tháng 5 năm 2026.") == [("Bộ Công Thương", None)]
    # đoạn viết liền
    assert got("Để kịp tiến độ, Thủ tướng Chính phủ yêu cầu Bộ Xây dựng rà soát các dự án, báo cáo trước ngày 30/6/2026.") == \
        [("Bộ Xây dựng", "2026-06-30")]
    # không tách được cơ quan thì vẫn giữ thời hạn; mốc đã qua là lời kể
    assert got("Trên cơ sở đó, đơn vị tổng hợp báo cáo chung và trình lãnh đạo xem xét trước ngày 30 tháng 6 năm 2026.") == [(None, "2026-06-30")]
    assert got("Các dự án phê duyệt trước ngày 01 tháng 7 năm 2025 tiếp tục thực hiện theo quyết định đã ban hành.") == []


def test_draft_leaves_reference_out() -> None:
    data = {"abstract": "V/v chính sách nghệ thuật biểu diễn", "orgName": "Văn phòng Chính phủ",
            "purpose": "Bộ Văn hóa, Thể thao và Du lịch trình ba đề án năm 2013.", "recipients": ["Bộ Tài chính"],
            "references": [{"text": "Bộ Giáo dục và Đào tạo xây dựng Thông tư liên tịch, ban hành trong quý III năm 2014. Bộ Tài chính góp ý."}]}
    kept = ["Bộ Văn hóa, Thể thao và Du lịch trình ba đề án năm 2013.", "Bộ Tài chính phối hợp thực hiện."]
    body = "\n\n".join([kept[0], "Cần xây dựng Thông tư liên tịch với Bộ Giáo dục và Đào tạo.", "Hoàn thành trong năm 2014.", kept[1],
                        "Nơi nhận: Bộ Tài chính"])
    assert draft.tidy(body, data).split("\n\n") == kept


def test_draft_by_points() -> None:
    data = {"docType": "Công văn", "abstract": "V/v tháo gỡ khó khăn dự án hồ chứa", "orgName": "Văn phòng Chính phủ", "length": "MEDIUM",
            "purpose": "Phó Thủ tướng Nguyễn Văn A: Bộ Tài chính cân đối 850 tỷ đồng còn thiếu, báo cáo Phó Thủ tướng trước ngày 28/02/2027; "
                       "Bộ Công an điều tra; UBND tỉnh Nghệ An hoàn thành việc giải phóng mặt bằng trước 30/6/2027."}
    head, parts = draft.points(data["purpose"])
    assert head == "Phó Thủ tướng Nguyễn Văn A" and len(parts) == 3, (head, parts)
    asked = draft.request(data)["messages"][0]["content"]
    assert "Bộ Công an điều tra" not in asked  # ý ngắn giữ nguyên, không đưa cho model
    good = "Bộ Tài chính cân đối số kinh phí 850 tỷ đồng còn thiếu và báo cáo Phó Thủ tướng trước ngày 28 tháng 02 năm 2027."
    swapped = "Bộ Công an hoàn thành việc giải phóng mặt bằng tại tỉnh Nghệ An trước ngày 30/6/2027."
    body = draft.finish(data, json.dumps({"points": [good, swapped]}))["body"].split("\n\n")
    assert body[0] == "Văn phòng Chính phủ truyền đạt ý kiến của Phó Thủ tướng Nguyễn Văn A về việc tháo gỡ khó khăn dự án hồ chứa như sau:", body
    assert body[1:3] == [good, "Bộ Công an điều tra."], body
    assert body[3] == "UBND tỉnh Nghệ An hoàn thành việc giải phóng mặt bằng trước 30/6/2027.", body  # giao nhầm cơ quan thì lấy lại câu gốc
    assert not draft.faithful("Bộ Y tế đã báo cáo tình hình.", "Bộ Y tế báo cáo tình hình", "")
    assert not draft.faithful("Báo cáo trước ngày 16/9/2025.", "Báo cáo trước 15/9/2025", "")


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
