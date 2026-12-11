"""กรอกข้อมูลลงแบบฟอร์ม .docx ต้นฉบับ โดยแก้เฉพาะ word/document.xml"""
import io
import re
import zipfile
from xml.sax.saxutils import escape

from insignia_data import CLASSES, Person, received_date

CHECKED = 'w:char="F052"'   # Wingdings 2: ช่องที่มีเครื่องหมายถูก
UNCHECKED = 'w:char="F0A3"'  # Wingdings 2: ช่องว่าง

# run ที่มีข้อความ LABEL ตามด้วย run ช่องว่าง (เส้นประให้กรอก)
_BLANK_AFTER = (r"(<w:t>{label}</w:t></w:r>(?:<w:proofErr[^>]*/>)*"
                r"<w:r(?: [^>]*)?>(?:<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)?"
                r"<w:t xml:space=\"preserve\">)( +)(</w:t>)")


def _fill_blank(xml: str, label: str, value: str) -> tuple:
    """ใส่ค่าแทนช่องว่างหลัง label คืน (xml ใหม่, จำนวนตัวอักษรที่ยาวเกินช่องเดิม)"""
    if not value:
        return xml, 0
    pat = re.compile(_BLANK_AFTER.format(label=re.escape(label)), re.S)
    m = pat.search(xml)
    if not m:
        raise ValueError(f"หาตำแหน่ง \"{label}\" ในแบบฟอร์มไม่เจอ")
    text = f" {escape(value)} "
    over = max(0, len(text) - len(m.group(2)))
    return xml[:m.start()] + m.group(1) + text + m.group(3) + xml[m.end():], over


def _shrink_blank(xml: str, label: str, n: int) -> str:
    """ย่อช่องว่างหลัง label ลง n ตัว (เหลืออย่างน้อย 2) เพื่อไม่ให้บรรทัดล้น"""
    if n <= 0:
        return xml
    pat = re.compile(_BLANK_AFTER.format(label=re.escape(label)), re.S)
    return pat.sub(lambda m: m.group(1) + " " * max(2, len(m.group(2)) - n) + m.group(3), xml, count=1)


# ความกว้างบรรทัด "ตอนที่ ... ราชกิจจานุเบกษา <วันที่>" ในเซลล์: วัดจาก Word ได้ว่า
# ขนาดฟอนต์(pt) x ความกว้างข้อความ <= ~570 จึงไม่ตัดบรรทัด (ตัดเมื่อ >= 576)
# ความกว้าง: ตัวอักษรละ 1, ช่องว่าง/จุด ละ 0.5, ไม่นับสระบน/ล่าง วรรณยุกต์
_LINE_BUDGET = 555
_MIN_PT = 12
_COMBINING = set(map(chr, [0x0E31, *range(0x0E34, 0x0E3B), *range(0x0E47, 0x0E4F)]))


def _line_width(t: str) -> float:
    return sum(0.5 if ch in " ." else 1 for ch in t if ch not in _COMBINING)


def _fit_last_line(cell: str, award) -> str:
    """ย่อฟอนต์บรรทัด ตอนที่ ให้พอดี 1 บรรทัด (ถ้าตัดบรรทัด ฟอร์มจะล้นไปหน้า 2)"""
    paras = re.findall(r"<w:p[ >].*?</w:p>", cell, re.S)
    last = paras[-1]
    sizes = [int(v) for v in re.findall(r'<w:szCs w:val="(\d+)"/>', last)]
    if not sizes:
        return cell
    base = max(sizes) / 2
    n = _line_width(f"ตอนที่ {award.section} ราชกิจจานุเบกษา {award.gazette_date} .")
    pt = max(_MIN_PT, min(base, int(2 * _LINE_BUDGET / n) / 2))
    if pt >= base:
        return cell
    hp = int(pt * 2)
    new = re.sub(r'(<w:sz(?:Cs)? w:val=")\d+("/>)', lambda m: f"{m.group(1)}{hp}{m.group(2)}", last)
    return cell.replace(last, new, 1)


def _rpr_of(xml: str, label: str) -> str:
    m = re.search(r"<w:r(?: [^>]*)?>(<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)<w:t>" + re.escape(label) + "</w:t>", xml, re.S)
    return m.group(1) if m else ""


def _fill_name(xml: str, label: str, value: str) -> str:
    """แทน tab 2 ตัวแรกหลังคำว่า ชื่อ/สกุล ด้วยข้อความ (คงรูปแบบ run เดิมไว้)
    ใช้ 2 ตัวเพื่อให้ความยาวบรรทัดไม่ล้นไปบรรทัดใหม่"""
    if not value:
        return xml
    run = r"<w:r(?: [^>]*)?>(?:<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>)?"
    pat = re.compile(r"(<w:t>" + re.escape(label) + r"</w:t></w:r>" + run + r")<w:tab/></w:r>" + run + r"<w:tab/>", re.S)
    new, n = pat.subn(lambda m: m.group(1) + f'<w:t xml:space="preserve">  {escape(value)}  </w:t>', xml, count=1)
    if n != 1:
        raise ValueError(f"หาตำแหน่ง \"{label}\" ในแบบฟอร์มไม่เจอ")
    return new


def _fill_row(row: str, award) -> str:
    row = row.replace(UNCHECKED, CHECKED, 1)
    cells = re.findall(r"<w:tc>.*?</w:tc>", row, re.S)
    # ช่อง "รับเมื่อ": ย่อหน้าว่างในเซลล์ที่ 2
    date = received_date(award.year)
    if date:
        rpr = _rpr_of(row, "หน้า")
        c1 = re.sub(r"</w:p>", f'<w:r>{rpr}<w:t xml:space="preserve">{escape(date)}</w:t></w:r></w:p>', cells[1], count=1)
        row = row.replace(cells[1], c1, 1)
    c2 = cells[2]
    c2, _ = _fill_blank(c2, "หน้า", award.page)
    c2, _ = _fill_blank(c2, "(เล่มที่", award.volume_no)
    c2, over = _fill_blank(c2, ") เล่ม", award.book)
    c2 = _shrink_blank(c2, "หน้า", over)
    c2, over = _fill_blank(c2, "ที่", award.section)
    c2 = _shrink_blank(c2, "บกษา", over)
    if award.gazette_date:
        c2, _ = _fill_blank(c2, "บกษา", award.gazette_date)
        c2 = _fit_last_line(c2, award)
    return row.replace(cells[2], c2, 1)


def fill_xml(xml: str, person: Person) -> str:
    start = xml.find("<w:tbl>")
    head, table = xml[:start], xml[start:]
    head = _fill_name(head, "ชื่อ", f"{person.prefix}{person.first}")
    head = _fill_name(head, "สกุล", person.last)
    # ท้ายบรรทัดชื่อมีช่องว่างยาว (เส้นประ) — ย่อลงตามความยาวนามสกุลเพื่อไม่ให้ขึ้นบรรทัดใหม่
    head = re.sub(r"(<w:tab/><w:t xml:space=\"preserve\">)( +)(</w:t>)",
                  lambda m: m.group(1) + " " * max(0, len(m.group(2)) - len(person.last) - 4) + m.group(3),
                  head, count=1)

    rows = re.findall(r"<w:tr[ >].*?</w:tr>", table, re.S)
    if len(rows) != len(CLASSES) + 1:
        raise ValueError(f"ตารางในแบบฟอร์มมี {len(rows)} แถว แต่คาดว่าจะมี {len(CLASSES) + 1}")
    for row, (abbr, _) in zip(rows[1:], CLASSES):
        if abbr not in row and abbr.rstrip(".") not in row:
            raise ValueError(f"แถวของชั้น {abbr} ในแบบฟอร์มไม่ตรงลำดับ")
        award = person.award_for(abbr)
        if award:
            table = table.replace(row, _fill_row(row, award), 1)
    return head + table


def fill(template: str, person: Person, out_path: str) -> None:
    # สร้างทั้งไฟล์ในหน่วยความจำก่อน ถ้าผิดพลาดจะไม่ทับไฟล์เดิม
    buf = io.BytesIO()
    with zipfile.ZipFile(template) as src, zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            data = src.read(info.filename)
            if info.filename == "word/document.xml":
                data = fill_xml(data.decode("utf-8"), person).encode("utf-8")
            dst.writestr(info, data)
    with open(out_path, "wb") as f:
        f.write(buf.getvalue())
