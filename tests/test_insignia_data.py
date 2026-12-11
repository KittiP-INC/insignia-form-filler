import datetime
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from insignia_data import (CLASSES, clean, group_people, normalize_class,
                           received_date, search)


def row(first, last, cls, prefix="นาง", year=2560.0, book=134.0, section="52 ข",
        page=85.0, volume_no="6/2", unit="กองคลัง", position="ครู"):
    return {"คำนำหน้า": prefix, "ชื่อ": first, "สกุล": last, "สังกัด": unit,
            "ตำแหน่ง": position, "ปี พ.ศ.": year, "ชั้นตรา": cls, "เล่ม": book,
            "ตอน": section, "หน้า": page, "เล่มที่": volume_no}


def test_classes_order():
    assert [c[0] for c in CLASSES] == ["บ.ม.", "บ.ช.", "จ.ม.", "จ.ช.", "ต.ม.", "ต.ช.",
                                       "ท.ม.", "ท.ช.", "ป.ม.", "ป.ช.", "ร.จ.พ."]


def test_normalize_class():
    got = [normalize_class(s) for s in ["ท.ช.", "ทช", "ทช.", "ร.จ.พ.", "รจพ", "บ.ม", " ต.ม. ", "xyz", "-", None]]
    assert got == ["ท.ช.", "ท.ช.", "ท.ช.", "ร.จ.พ.", "ร.จ.พ.", "บ.ม.", "ต.ม.", None, None, None]


def test_clean():
    assert clean(139.0) == "139"
    assert clean("139") == "139"
    assert clean("-") == ""
    assert clean(None) == ""
    assert clean(" สมหญิง   ") == "สมหญิง"
    assert clean("   11ข ") == "11ข"
    assert clean("พิเศษ  3 ข") == "พิเศษ 3 ข"


def test_volume_no_from_auto_date():
    # "6/2" typed in sheet became a date 2024-02-06 (day 6, month 2)
    p = group_people([row("ก", "ข", "ท.ม.", volume_no=datetime.datetime(2024, 2, 6))])
    assert p["ก ข"].awards[0].volume_no == "6/2"


def test_page_strip_word():
    p = group_people([row("ก", "ข", "ท.ม.", page="หน้า 6")])
    assert p["ก ข"].awards[0].page == "6"


def test_received_date():
    assert received_date("2559") == "5 ธันวาคม 2559"
    assert received_date("2560") == "28 กรกฎาคม 2560"
    assert received_date("") == ""


def test_group_merges_spaces_and_prefix_and_drops_dupes():
    rows = [row("สมหญิง   ", "ทดสอบดี", "ทช", prefix="นางสาว", year=2563.0),
            row("สมหญิง", "ทดสอบดี ", "ท.ช.", prefix="นาง", year="2563"),
            row("สมหญิง", "ทดสอบดี", "รจพ", year=2564.0)]
    people = group_people(rows)
    assert list(people) == ["สมหญิง ทดสอบดี"]
    p = people["สมหญิง ทดสอบดี"]
    assert sorted(a.cls for a in p.awards) == ["ท.ช.", "ร.จ.พ."]
    assert p.warnings == []
    assert p.prefix == "นาง"  # latest row's prefix wins


def test_group_warns_conflict_and_unknown():
    rows = [row("ก", "ข", "ท.ม.", page=85.0), row("ก", "ข", "ทม", page=90.0, year=2561.0),
            row("ก", "ข", "ร.ง.ช.")]
    p = group_people(rows)["ก ข"]
    assert len([a for a in p.awards if a.cls == "ท.ม."]) == 2
    assert any("ท.ม." in w for w in p.warnings)
    assert any("ร.ง.ช." in w for w in p.warnings)


def test_rows_without_class_still_listed():
    p = group_people([row("ก", "ข", None, year=None)])["ก ข"]
    assert p.awards == []


def test_search_tokens():
    people = group_people([row("สมหญิง", "ทดสอบดี", "ทช"), row("สมชาย", "ใจดี", "ท.ม.", prefix="นาย")])
    assert [p.key for p in search(people, "สมหญิง ทดสอ")] == ["สมหญิง ทดสอบดี"]
    assert [p.key for p in search(people, "  สมชาย ")] == ["สมชาย ใจดี"]
    assert search(people, "") == []


def test_all_units_kept_for_same_name():
    p = group_people([row("ก", "ข", "ท.ม.", unit="กองช่าง"), row("ก", "ข", "ท.ช.", unit="กองคลัง"),
                      row("ก", "ข", "ต.ม.", unit="กองช่าง")])["ก ข"]
    assert p.units == ["กองช่าง", "กองคลัง"]


def test_year_with_text():
    p = group_people([row("ก", "ข", "ท.ม.", year="2560 (ย้อนหลัง)")])["ก ข"]
    assert p.awards[0].year == "2560"
    assert p.warnings == []


def test_missing_year_warns():
    p = group_people([row("ก", "ข", "ท.ม.", year="-")])["ก ข"]
    assert any("ปี" in w and "ท.ม." in w for w in p.warnings)


def test_date_in_page_or_section_warns():
    p = group_people([row("ก", "ข", "ท.ม.", page=datetime.datetime(2026, 1, 12),
                          section=datetime.datetime(2024, 2, 3))])["ก ข"]
    a = p.awards[0]
    assert "00:00" not in a.page and "00:00" not in a.section
    assert any("หน้า" in w for w in p.warnings) and any("ตอน" in w for w in p.warnings)


def test_row_with_data_but_no_class_warns():
    p = group_people([row("ก", "ข", None, page=12.0, book=134.0)])["ก ข"]
    assert p.awards == []
    assert any("ไม่มีชั้นตรา" in w for w in p.warnings)


def test_row_without_class_and_data_is_silent():
    p = group_people([row("ก", "ข", "-", year="-", page="-", book="-", section="-", volume_no="-")])["ก ข"]
    assert p.warnings == []


def test_key_no_trailing_space_when_surname_empty():
    people = group_people([row("สมชาย ใจดี", None, "ท.ม."), row("สมชาย", "ใจดี", "ท.ช.")])
    assert list(people) == ["สมชาย ใจดี"]


def test_clean_strips_control_and_zero_width():
    assert clean("ก\u200bข\x01ค\u00a0ง") == "กขค ง"


def test_conflict_warning_mentions_volume_no():
    p = group_people([row("ก", "ข", "ท.ม.", volume_no="6/1"), row("ก", "ข", "ท.ม.", volume_no="6/2")])["ก ข"]
    assert any("6/1" in w and "6/2" in w for w in p.warnings)


def test_bad_google_file_falls_back(tmp_path, monkeypatch):
    import insignia_data
    bad = tmp_path / "bad.xlsx"
    bad.write_bytes(b"not a zip")
    calls = []

    def fake_fetch(cfg):
        calls.append(1)
        return (str(bad), "Google Sheet (x)") if len(calls) == 1 else (
            os.path.join(insignia_data.HERE, "INSIGNIA.xlsx"), "ไฟล์ในเครื่อง")
    monkeypatch.setattr(insignia_data, "fetch_source", fake_fetch)
    people, label = insignia_data.load_people({"sheet_name": "ขรกAll"})
    assert len(people) > 100
    assert "ไฟล์ในเครื่อง" in label and "Google" in label


def test_local_config_overrides_and_validates(tmp_path, monkeypatch):
    import insignia_data
    import json
    import pytest
    (tmp_path / "config.json").write_text(json.dumps({"sheet_url": "", "sheet_name": "ขรกAll"}), encoding="utf-8")
    monkeypatch.setattr(insignia_data, "HERE", str(tmp_path))
    assert insignia_data.load_config()["sheet_url"] == ""
    insignia_data.save_sheet_url("https://docs.google.com/spreadsheets/d/abc_123/edit")
    assert insignia_data.load_config()["sheet_url"].endswith("abc_123/edit")
    with pytest.raises(ValueError):
        insignia_data.save_sheet_url("https://evil.example/x")


def test_gazette_date_formats():
    from insignia_data import gazette_date
    assert gazette_date(datetime.datetime(2565, 3, 31)) == "31 มี.ค. 2565"
    assert gazette_date(datetime.datetime(2021, 5, 1)) == "1 พ.ค. 2564"  # ปี ค.ศ.
    assert gazette_date("1/5/64") == "1 พ.ค. 2564"
    assert gazette_date("23/7/2548") == "23 ก.ค. 2548"
    assert gazette_date(" 9 พฤษภาคม 2560 ") == "9 พ.ค. 2560"
    assert gazette_date("21 พฤศจิกายน 2566") == "21 พ.ย. 2566"
    assert gazette_date("1 มกราคม 2560") == "1 ม.ค. 2560"
    assert gazette_date("-") == "" and gazette_date(None) == ""


def test_group_reads_gazette_date():
    r = row("สมศรี", "ดีมาก", "ท.ม.")
    r["วันประกาศใน รจก."] = datetime.datetime(2560, 10, 16)
    p = group_people([r])["สมศรี ดีมาก"]
    assert p.award_for("ท.ม.").gazette_date == "16 ต.ค. 2560"
