"""Test phần đọc hộ chiếu của trat-form (trat/passport.py): python -m scripts.test_passport

Người, số hộ chiếu trong test đều bịa (scripts/passport_synth.py)."""
import random

from scripts import passport_synth as synth
from trat.formmodel import people_only
from trat.passport import check, members, mrz, read

PAGE = """PASSPORT | GERMANY
Type/Type Code of issuing State | PASSPORT NO.
P | D | PG7066907
Name/Surname/Nom
SCHMIDT
Vornamen/Given names/Prẻnoms
O NATIONALITY GRETA
GERMANY
DATE OF BIRTH | Sexe/Sex
24 APR 1992 | F/F
Date de délivrance/Date of issue | DATE OF EXPIRY
19 FEB 2020 | 19 FEB 2025
PND CCSCHMIDTSGGRETAS688668688886
PG70669074D669204247F25021956888888866"""


def test_check_digit() -> None:
    assert check("520727") == "3"  # ví dụ trong ICAO 9303
    assert check("D23145890") == "7"
    assert check("740812") == "2"


def test_mrz_round_trip() -> None:
    random.seed(4)
    for _ in range(200):
        p = synth.person()
        first, second = synth.mrz(p)
        got = mrz(first + "\n" + second)
        assert len(first) == len(second) == 44
        assert got["number"] == p["number"], (got, p["number"])
        assert got["dob"] == f"{p['dob'][2]}-{p['dob'][1]:02d}-{p['dob'][0]:02d}", (got, p["dob"])
        assert got["sex"] == p["sex"] and got["nation3"] == p["code3"], got


def test_wrong_digit_is_dropped() -> None:
    line = "L898902C36UTO7408122F1204159ZE184226B<<<<<10"
    assert mrz(line)["number"] == "L898902C3" and mrz(line)["dob"] == "1974-08-12"
    assert "number" not in mrz(line.replace("L898902C36", "L898902C46"))


def test_page_without_readable_code() -> None:
    got = read(PAGE)
    assert got["fullName"] == "GRETA SCHMIDT", got
    assert (got["passportNumber"], got["dateOfBirth"], got["gender"]) == ("PG7066907", "1992-04-24", "Nữ"), got
    assert (got["passportIssueDate"], got["passportExpiryDate"], got["currentNationalityCode"]) == ("2020-02-19", "2025-02-19", "DE"), got


def test_several_passports_in_one_file() -> None:
    other = PAGE.replace("PG7066907", "CK1234567").replace("GRETA", "HANNA").replace("PG70669074D", "CK12345670D")
    assert [m["passportNumber"] for m in members(PAGE + "\n" + other)] == ["PG7066907", "CK1234567"]


def test_other_papers() -> None:
    form = "ĐƠN ĐỀ NGHỊ HOẠT ĐỘNG BÁO CHÍ\nHọ và tên/Full name: A\nNgày sinh/Date of birth: 01/02/1980\nQuốc tịch/Nationality: Pháp\nSố hộ chiếu/Passport number: CK1234567\nDate of issue: 01/02/2020"
    assert members(form) == [] and members("Công văn về việc cử cán bộ") == [] and members("") == []


def test_papers_about_nobody() -> None:
    from trat.formmodel import fold
    from trat.passport import ABOUT_PERSON, PRESS_FORM
    for text in ("ELECTRONIC TICKET\nPassenger: SATO/KENJI MR\nNRT - HAN 12MAY27", "DANH MỤC PHƯƠNG TIỆN KỸ THUẬT\n1 Máy quay phim Sony FX6"):
        assert not ABOUT_PERSON.search(fold(text)) and not PRESS_FORM.search(fold(text)), text
    assert ABOUT_PERSON.search(fold("Ông A, sinh ngày 01/02/1980")) and ABOUT_PERSON.search(fold("Passport No. 123"))


def test_fills_the_schema() -> None:
    schema = {"properties": {"pressAgency": {}, "provinces": {}, "members": {"items": {"properties": {"fullName": {}, "currentNationalityCode": {"enum": ["FR", None]}, "email": {}}}}}}
    assert people_only(members(PAGE), schema) == {"pressAgency": None, "provinces": [], "members": [{"fullName": "GRETA SCHMIDT", "currentNationalityCode": None, "email": None}]}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("qua", name)
