"""Test phần lấy thông tin người từ giấy tờ đính kèm (trat.papers), không cần model: python -m scripts.test_papers"""
import json

from trat.papers import is_personal, members, request


def answer(*people: dict) -> str:
    return json.dumps({"people": list(people)}, ensure_ascii=False)


def test_which_papers() -> None:
    assert is_personal("CURRICULUM VITAE\nReporter, Asia desk") and is_personal("THẺ NHÀ BÁO\nHọ và tên: A")
    assert not is_personal("ĐƠN ĐỀ NGHỊ CẤP THẺ PHÓNG VIÊN\nKính gửi: Vụ A") and not is_personal("Application for press card")
    assert not is_personal("Danh sách phóng viên kèm lý lịch"), "danh sách để model gắn nhãn đọc"


def test_keeps_only_what_the_paper_says() -> None:
    text = "Surname: WEBER\nGiven names: HANS\nCitizenship: German\nDate of birth: 02.11.1968"
    row = members(answer({"name": "HANS WEBER", "born": "02.11.1968", "nationality": "German", "job": "Kỹ sư", "phone": "N/A"}), text)[0]
    assert (row["fullName"], row["dateOfBirth"], row["currentNationalityCode"]) == ("HANS WEBER", "1968-11-02", "DE")
    assert "position" not in row and "phone" not in row
    assert members(answer({"name": "Người Không Có"}), text) == []


def test_name_on_two_lines() -> None:
    text = "PRESS CARD\nSurname: FERREIRA\nGiven names: JOANA MARIA\nCitizenship: Portuguese"
    assert members(answer({"name": "JOANA MARIA", "nationality": "Portuguese"}), text)[0]["fullName"] == "JOANA MARIA FERREIRA"


def test_card_number_is_not_a_passport() -> None:
    assert "passportNumber" not in members(answer({"name": "A B", "passport": "AB12345678CD"}), "A B\nCard No AB12345678CD")[0]
    assert members(answer({"name": "A B", "passport": "M55120984"}), "A B\nPassport No: M55120984")[0]["passportNumber"] == "M55120984"


def test_broken_answer() -> None:
    assert members('{"people": [{"name": "A', "A") is None and members("[]", "A") is None


def test_sex_label_beside_the_name() -> None:
    sent = request("Họ và tên: Đỗ Quang Minh Nam, nữ: Nam")["messages"][0]["content"]
    assert "Đỗ Quang Minh \nGiới tính: Nam" in sent


if __name__ == "__main__":
    for name, run in list(globals().items()):
        if name.startswith("test_"):
            run()
            print("qua", name)
