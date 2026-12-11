import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from fill_form import fill
from insignia_data import Award, Person

TEMPLATE = os.path.join(ROOT, "แบบฟอร์มการได้รับเครื่องราชอิสริยาภรณ์.docx")


def text(xml):
    return "".join(re.findall(r"<w:t(?: [^>]*)?>([^<]*)</w:t>", xml))


def make(tmp_path, person):
    out = str(tmp_path / "out.docx")
    fill(TEMPLATE, person, out)
    return out, zipfile.ZipFile(out).read("word/document.xml").decode("utf-8")


def person(**kw):
    p = Person("สมชาย ใจดี", "นาย", "สมชาย", "ใจดี", "กอง", "ตำแหน่ง")
    p.awards = [Award("ท.ม.", "2560", "134", "52 ข", "85", "6/2"),
                Award("บ.ม.", "2549", "124", "10 ข", "221", "6")]
    for k, v in kw.items():
        setattr(p, k, v)
    return p


def test_rows_filled(tmp_path):
    _, xml = make(tmp_path, person())
    rows = re.findall(r"<w:tr[ >].*?</w:tr>", xml, re.S)
    assert len(rows) == 12
    tm = text(rows[7])  # row 7 = ท.ม.
    for s in ["28 กรกฎาคม 2560", "85", "6/2", "134", "52 ข"]:
        assert s in tm
    bm = text(rows[1])
    for s in ["5 ธันวาคม 2549", "221", "124", "10 ข"]:
        assert s in bm
    assert "กรกฎาคม" not in text(rows[3])  # จ.ม. not received → blank


def test_checkbox(tmp_path):
    _, xml = make(tmp_path, person())
    assert xml.count('w:char="F052"') == 2
    assert xml.count('w:char="F0A3"') == 9


def test_name_line(tmp_path):
    _, xml = make(tmp_path, person())
    pre = text(xml[:xml.find("<w:tbl>")])
    assert "นายสมชาย" in pre and "ใจดี" in pre
    assert pre.index("นายสมชาย") < pre.index("สกุล") < pre.index("ใจดี")


def test_name_replaces_two_tabs_each(tmp_path):
    _, xml = make(tmp_path, person())
    tmpl = zipfile.ZipFile(TEMPLATE).read("word/document.xml").decode("utf-8")
    head = lambda x: x[:x.find("<w:tbl>")]
    assert head(tmpl).count("<w:tab/>") - head(xml).count("<w:tab/>") == 4


def test_long_section_shrinks_trailing_blank(tmp_path):
    p = person(awards=[Award("ป.ม.", "2568", "143", "พิเศษ 11 ข", "190", "")])
    _, xml = make(tmp_path, p)
    row = re.findall(r"<w:tr[ >].*?</w:tr>", xml, re.S)[9]
    after = re.search(r"บกษา</w:t></w:r>.*?<w:t xml:space=\"preserve\">( +)</w:t>", row, re.S).group(1)
    assert len(after) < 11


def test_xml_escaped(tmp_path):
    _, xml = make(tmp_path, person(last="A&B<C"))
    assert "A&amp;B&lt;C" in xml


def test_other_parts_untouched(tmp_path):
    out, _ = make(tmp_path, person())
    a, b = zipfile.ZipFile(TEMPLATE), zipfile.ZipFile(out)
    assert a.namelist() == b.namelist()
    for n in a.namelist():
        if n != "word/document.xml":
            assert a.read(n) == b.read(n), n


def test_empty_person_keeps_layout(tmp_path):
    _, xml = make(tmp_path, person(awards=[]))
    tmpl = zipfile.ZipFile(TEMPLATE).read("word/document.xml").decode("utf-8")
    assert text(xml[xml.find("<w:tbl>"):]) == text(tmpl[tmpl.find("<w:tbl>"):])


def test_failed_fill_keeps_previous_file(tmp_path, monkeypatch):
    import fill_form
    out = tmp_path / "out.docx"
    out.write_bytes(b"previous good file")
    monkeypatch.setattr(fill_form, "fill_xml", lambda *a: (_ for _ in ()).throw(ValueError("boom")))
    try:
        fill_form.fill(TEMPLATE, person(), str(out))
    except ValueError:
        pass
    assert out.read_bytes() == b"previous good file"
    assert [f.name for f in tmp_path.iterdir()] == ["out.docx"]
