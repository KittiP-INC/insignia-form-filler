"""อ่านข้อมูลเครื่องราชฯ จาก Google Sheet / ไฟล์ xlsx แล้วรวมเป็นรายคน"""
import datetime
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.request
from dataclasses import dataclass, field

# ตอนติดตั้งเป็นโปรแกรม (.exe) ไฟล์ข้อมูล/config อยู่ข้าง exe
HERE = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
        else os.path.dirname(os.path.abspath(__file__)))

# ลำดับตรงกับแถวในตารางของแบบฟอร์ม (แถวที่ 1-11)
CLASSES = [
    ("บ.ม.", "เบญจมาภรณ์มงกุฎไทย"),
    ("บ.ช.", "เบญจมาภรณ์ช้างเผือก"),
    ("จ.ม.", "จัตุรถาภรณ์มงกุฎไทย"),
    ("จ.ช.", "จัตุรถาภรณ์ช้างเผือก"),
    ("ต.ม.", "ตริตาภรณ์มงกุฎไทย"),
    ("ต.ช.", "ตริตาภรณ์ช้างเผือก"),
    ("ท.ม.", "ทวีติยาภรณ์มงกุฎไทย"),
    ("ท.ช.", "ทวีติยาภรณ์ช้างเผือก"),
    ("ป.ม.", "ประถมาภรณ์มงกุฎไทย"),
    ("ป.ช.", "ประถมาภรณ์ช้างเผือก"),
    ("ร.จ.พ.", "เหรียญจักรพรรดิมาลา"),
]
_CLASS_KEYS = {abbr.replace(".", ""): abbr for abbr, _ in CLASSES}

_INVISIBLE = re.compile("[" + "".join(map(chr, [*range(0, 9), 11, 12, *range(14, 32),
                                                0x200B, 0x200C, 0x200D, 0xFEFF])) + "]")

COLUMNS = ["คำนำหน้า", "ชื่อ", "สกุล", "สังกัด", "ตำแหน่ง", "ปี พ.ศ.",
           "ชั้นตรา", "เล่ม", "ตอน", "หน้า", "เล่มที่"]
GAZETTE_DATE = "วันประกาศใน รจก."  # ไม่บังคับ — ไฟล์เก่าที่ไม่มีคอลัมน์นี้ยังใช้ได้
OPTIONAL_COLUMNS = [GAZETTE_DATE]

THAI_MONTHS = ["มกราคม", "กุมภาพันธ์", "มีนาคม", "เมษายน", "พฤษภาคม", "มิถุนายน",
               "กรกฎาคม", "สิงหาคม", "กันยายน", "ตุลาคม", "พฤศจิกายน", "ธันวาคม"]
THAI_MONTHS_ABBR = ["ม.ค.", "ก.พ.", "มี.ค.", "เม.ย.", "พ.ค.", "มิ.ย.",
                    "ก.ค.", "ส.ค.", "ก.ย.", "ต.ค.", "พ.ย.", "ธ.ค."]


def clean(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        v = str(int(v)) if v.is_integer() else str(v)
    s = _INVISIBLE.sub("", str(v))  # ลบอักขระควบคุม / ช่องว่างล่องหน ที่ติดมาจากการคัดลอก
    s = re.sub(r"\s+", " ", s).strip()
    return "" if s == "-" else s


def normalize_class(s):
    key = re.sub(r"[\s.]", "", clean(s))
    return _CLASS_KEYS.get(key) if key else None


def received_date(year: str) -> str:
    if not year or not year.isdigit():
        return ""
    return f"5 ธันวาคม {year}" if int(year) <= 2559 else f"28 กรกฎาคม {year}"


def _volume_no(v) -> str:
    # ค่าอย่าง "6/2" ถูกชีตแปลงเป็นวันที่ (วัน 6 เดือน 2) → แปลงกลับ
    if isinstance(v, (datetime.datetime, datetime.date)):
        return f"{v.day}/{v.month}"
    return clean(v)


def _thai_year(y: int) -> int:
    if y < 100:
        return 2500 + y  # 64 → 2564
    return y + 543 if y < 2400 else y  # ปี ค.ศ. → พ.ศ.


def gazette_date(v) -> str:
    """วันประกาศในราชกิจจาฯ → "31 มี.ค. 2565" (ชีตมีทั้งวันที่จริงและข้อความหลายแบบ)"""
    if isinstance(v, (datetime.datetime, datetime.date)):
        return f"{v.day} {THAI_MONTHS_ABBR[v.month - 1]} {_thai_year(v.year)}"
    s = clean(v)
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{2}|\d{4})", s)
    if m and 1 <= int(m.group(2)) <= 12:
        return f"{int(m.group(1))} {THAI_MONTHS_ABBR[int(m.group(2)) - 1]} {_thai_year(int(m.group(3)))}"
    # ข้อความในชีตใช้ชื่อเดือนเต็ม → ตัวย่อ
    for full, abbr in zip(THAI_MONTHS, THAI_MONTHS_ABBR):
        s = re.sub(full + r"\.?", abbr, s)
    return s


def _page(v) -> str:
    return re.sub(r"^หน้า\s*", "", clean(v))


def _year(v) -> str:
    m = re.search(r"\d{4}", clean(v))
    return m.group(0) if m else ""


def _not_date(v, label, cls, warnings):
    """ค่าที่ชีตแปลงเป็นวันที่โดยไม่ตั้งใจ → แสดงเป็น วัน/เดือน และเตือนให้ตรวจ"""
    if isinstance(v, (datetime.datetime, datetime.date)):
        text = f"{v.day}/{v.month}"
        warnings.append(f"ชั้น {cls}: ช่อง {label} ในชีตถูกแปลงเป็นวันที่ — ใส่เป็น \"{text}\" ควรตรวจในชีต")
        return text
    return v


@dataclass
class Award:
    cls: str
    year: str
    book: str
    section: str
    page: str
    volume_no: str
    gazette_date: str = ""


@dataclass
class Person:
    key: str
    prefix: str
    first: str
    last: str
    unit: str
    position: str
    awards: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    units: list = field(default_factory=list)  # ทุกสังกัดที่พบ — ช่วยให้เห็นว่าอาจเป็นคนชื่อซ้ำกัน

    def award_for(self, cls):
        """รายการแรก (ปีน้อยสุด) ของชั้นตรานั้น หรือ None"""
        found = sorted((a for a in self.awards if a.cls == cls), key=lambda a: a.year or "9999")
        return found[0] if found else None


def group_people(rows) -> dict:
    people = {}
    for r in rows:
        first, last = clean(r.get("ชื่อ")), clean(r.get("สกุล"))
        if not first and not last:
            continue
        key = clean(f"{first} {last}")
        p = people.get(key)
        if p is None:
            p = people[key] = Person(key, "", first, last, "", "")
        # ข้อมูลส่วนตัวใช้แถวล่าสุดที่มีค่า
        p.prefix = clean(r.get("คำนำหน้า")) or p.prefix
        p.unit = clean(r.get("สังกัด")) or p.unit
        if p.unit and p.unit not in p.units:
            p.units.append(p.unit)
        p.position = clean(r.get("ตำแหน่ง")) or p.position

        raw_cls = clean(r.get("ชั้นตรา"))
        if not raw_cls:
            if any(clean(r.get(c)) for c in ("เล่ม", "ตอน", "หน้า", "เล่มที่")):
                p.warnings.append("มีแถวที่มีข้อมูลราชกิจจาฯ แต่ไม่มีชั้นตรา — ไม่ได้ใส่ในฟอร์ม ควรตรวจในชีต")
            continue
        cls = normalize_class(raw_cls)
        if cls is None:
            p.warnings.append(f"อ่านชั้นตรา \"{raw_cls}\" ไม่ออก — ไม่ได้ใส่ในฟอร์ม")
            continue
        w = []
        a = Award(cls, _year(r.get("ปี พ.ศ.")),
                  clean(_not_date(r.get("เล่ม"), "เล่ม", cls, w)),
                  clean(_not_date(r.get("ตอน"), "ตอน", cls, w)),
                  _page(_not_date(r.get("หน้า"), "หน้า", cls, w)),
                  _volume_no(r.get("เล่มที่")),
                  gazette_date(r.get(GAZETTE_DATE)))
        if a not in p.awards:
            p.awards.append(a)
            p.warnings += w
            if not a.year:
                p.warnings.append(f"ชั้น {cls} ไม่มีปี พ.ศ. ในชีต — ช่อง \"รับเมื่อ\" จะว่าง")
    for p in people.values():
        for abbr, _ in CLASSES:
            same = [a for a in p.awards if a.cls == abbr]
            if len(same) > 1:
                used = p.award_for(abbr)
                desc = " / ".join(f"ปี {a.year or '?'} ประกาศ {a.gazette_date or '-'} หน้า {a.page or '-'} เล่มที่ {a.volume_no or '-'} เล่ม {a.book or '-'} ตอน {a.section or '-'}" for a in same)
                p.warnings.append(f"ชั้น {abbr} มีข้อมูลมากกว่า 1 แถวและไม่ตรงกัน ({desc}) — ใช้แถวปี {used.year or '?'}")
    return people


def search(people: dict, query: str) -> list:
    tokens = query.split()
    if not tokens:
        return []
    out = [p for p in people.values()
           if all(t in f"{p.prefix}{p.first} {p.last}" for t in tokens)]
    return sorted(out, key=lambda p: p.key)


def load_rows(path: str, sheet: str) -> list:
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        it = wb[sheet].iter_rows(values_only=True)
        header = [clean(h) for h in next(it)]
        idx = {}
        for col in COLUMNS:
            if col not in header:
                raise ValueError(f"ไม่พบคอลัมน์ \"{col}\" ในชีต {sheet}")
            idx[col] = header.index(col)  # ใช้คอลัมน์แรกถ้าชื่อซ้ำ
        for col in OPTIONAL_COLUMNS:
            if col in header:
                idx[col] = header.index(col)
        return [{c: (r[i] if i < len(r) else None) for c, i in idx.items()} for r in it]
    finally:
        wb.close()


LOCAL_CONFIG = "config.local.json"  # ค่าเฉพาะเครื่อง (เช่น ลิงก์ชีต) — ไม่ถูกทับตอนอัปเดต ไม่ขึ้น GitHub


def load_config() -> dict:
    with open(os.path.join(HERE, "config.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    local = os.path.join(HERE, LOCAL_CONFIG)
    if os.path.exists(local):
        with open(local, encoding="utf-8") as f:
            cfg.update(json.load(f))
    return cfg


SHEET_URL = re.compile(r"^https://docs\.google\.com/spreadsheets/d/[\w-]+")


def save_sheet_url(url: str):
    """บันทึกลิงก์ Google Sheet ของเครื่องนี้ลง config.local.json"""
    url = (url or "").strip()
    if url and not SHEET_URL.match(url):
        raise ValueError("ลิงก์ต้องขึ้นต้นด้วย https://docs.google.com/spreadsheets/d/...")
    path = os.path.join(HERE, LOCAL_CONFIG)
    local = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            local = json.load(f)
    local["sheet_url"] = url
    with open(path, "w", encoding="utf-8") as f:
        json.dump(local, f, ensure_ascii=False, indent=2)


def fetch_source(cfg: dict) -> tuple:
    """คืน (path ของ xlsx, ป้ายบอกที่มา) — ลอง Google Sheet ก่อน ไม่ได้ใช้ไฟล์ในเครื่อง"""
    now = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    m = re.search(r"/d/([\w-]+)", cfg.get("sheet_url", ""))
    if m:
        url = f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=xlsx"
        tmp = None
        try:
            with urllib.request.urlopen(url, timeout=10) as resp:
                if "spreadsheetml" not in resp.headers.get("Content-Type", ""):
                    raise ValueError("ชีตยังไม่ได้แชร์แบบทุกคนที่มีลิงก์ดูได้")
                fd, tmp = tempfile.mkstemp(suffix=".xlsx")
                with os.fdopen(fd, "wb") as f:
                    shutil.copyfileobj(resp, f)
            return tmp, f"Google Sheet (ดึงเมื่อ {now})"
        except Exception as e:  # ออฟไลน์ / ไม่มีสิทธิ์ → ใช้ไฟล์ในเครื่อง
            err = str(e)
            if tmp and os.path.exists(tmp):
                os.remove(tmp)
    else:
        err = "ไม่ได้ตั้งลิงก์ Google Sheet"
    local = os.path.join(HERE, cfg.get("fallback_xlsx", "INSIGNIA.xlsx"))
    if not os.path.exists(local):
        raise FileNotFoundError(f"ดึง Google Sheet ไม่ได้ ({err}) และยังไม่มีไฟล์ Excel ในเครื่อง"
                                " — กด \"ตั้งลิงก์ Google Sheet\" หรือ \"เลือกไฟล์ Excel เอง...\" ด้านบน")
    mtime = datetime.datetime.fromtimestamp(os.path.getmtime(local)).strftime("%d/%m/%Y %H:%M")
    return local, f"ไฟล์ในเครื่อง {os.path.basename(local)} (แก้ไขล่าสุด {mtime}) — ดึง Google Sheet ไม่ได้: {err}"


def load_people_from_file(path: str, cfg=None) -> tuple:
    """โหลดจากไฟล์ xlsx ที่ผู้ใช้เลือกเอง"""
    cfg = cfg or load_config()
    people = group_people(load_rows(path, cfg.get("sheet_name", "ขรกAll")))
    now = datetime.datetime.now().strftime("%d/%m/%Y %H:%M")
    return people, f"ไฟล์ Excel ที่เลือก (โหลดเมื่อ {now})"


def load_people(cfg=None) -> tuple:
    cfg = cfg or load_config()
    sheet = cfg.get("sheet_name", "ขรกAll")
    path, label = fetch_source(cfg)
    if not label.startswith("Google"):
        return group_people(load_rows(path, sheet)), label
    try:
        return group_people(load_rows(path, sheet)), label
    except Exception as e:
        # ไฟล์ที่ดึงมาเสีย / ชีตถูกเปลี่ยนชื่อ → ลองไฟล์ในเครื่อง
        local, local_label = fetch_source({**cfg, "sheet_url": ""})
        people = group_people(load_rows(local, sheet))
        return people, local_label.split(" — ")[0] + f" — ข้อมูลจาก Google Sheet ใช้ไม่ได้: {e}"
    finally:
        os.remove(path)
