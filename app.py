"""หน้าเว็บค้นหาชื่อ → ตรวจทาน → สร้างแบบฟอร์ม Word (ทำงานบนเครื่องนี้เท่านั้น)"""
import json
import os
import re
import socket
import tempfile
import threading
import traceback
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import insignia_data as data
import updater
from fill_form import fill

HERE = data.HERE
STATE = {"people": {}, "source": "", "error": ""}
LOCK = threading.Lock()


def reload_data():
    try:
        people, label = data.load_people()
        with LOCK:
            STATE.update(people=people, source=label, error="")
    except Exception as e:
        traceback.print_exc()
        with LOCK:
            STATE.update(error=f"โหลดข้อมูลไม่สำเร็จ: {e}")


MAX_UPLOAD = 50 * 1024 * 1024


def use_uploaded_xlsx(content: bytes):
    """ตรวจไฟล์ Excel ที่เลือกมา ถ้าอ่านได้ → ใช้ข้อมูลนี้ทันที และเก็บไว้เป็นไฟล์สำรองตอนไม่มีเน็ต"""
    if not content.startswith(b"PK"):
        raise ValueError("ไฟล์นี้ไม่ใช่ไฟล์ Excel (.xlsx)")
    cfg = data.load_config()
    fd, tmp = tempfile.mkstemp(suffix=".xlsx", dir=HERE)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(content)
        try:
            people, label = data.load_people_from_file(tmp, cfg)
        except KeyError:
            raise ValueError(f"ในไฟล์นี้ไม่มีชีตชื่อ \"{cfg.get('sheet_name', 'ขรกAll')}\"")
        os.replace(tmp, os.path.join(HERE, cfg.get("fallback_xlsx", "INSIGNIA.xlsx")))
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)
    with LOCK:
        STATE.update(people=people, source=label, error="")


def person_view(p):
    rows = []
    for abbr, name in data.CLASSES:
        a = p.award_for(abbr)
        rows.append({"abbr": abbr, "name": name,
                     "received": data.received_date(a.year) if a else "",
                     "page": a.page if a else "", "volume_no": a.volume_no if a else "",
                     "book": a.book if a else "", "section": a.section if a else "",
                     "gazette_date": a.gazette_date if a else ""})
    return {"key": p.key, "display": f"{p.prefix}{p.first} {p.last}", "unit": ", ".join(p.units),
            "position": p.position, "rows": rows, "warnings": p.warnings}


def request_allowed(host, origin, port) -> bool:
    """รับเฉพาะคำขอจากหน้าเว็บของโปรแกรมนี้เอง (กันเว็บอื่นในเบราว์เซอร์สั่งงาน/อ่านรายชื่อ)"""
    ok = {f"127.0.0.1:{port}", f"localhost:{port}"}
    if host not in ok:
        return False
    return origin is None or origin in {f"http://{h}" for h in ok}


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|\s]+', "_", s).strip("_")


def generate(key):
    cfg = data.load_config()
    with LOCK:
        p = STATE["people"].get(key)
    if p is None:
        raise KeyError("ไม่พบรายชื่อนี้ ลองกดโหลดข้อมูลใหม่")
    out_dir = os.path.join(HERE, cfg.get("output_dir", "output"))
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, f"ฟอร์ม_{safe_name(p.first)}_{safe_name(p.last)}.docx")
    try:
        fill(os.path.join(HERE, cfg["template"]), p, out)
    except PermissionError:
        raise PermissionError("ไฟล์นี้เปิดค้างอยู่ใน Word — ปิดไฟล์ก่อนแล้วกดใหม่")
    os.startfile(out)
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        if request_allowed(self.headers.get("Host"), self.headers.get("Origin"), self.server.server_port):
            return True
        self.send(403, {"error": "forbidden"})
        return False

    def do_GET(self):
        self.safely(self.handle_get)

    def do_POST(self):
        self.safely(self.handle_post)

    def safely(self, fn):
        """ทุกข้อผิดพลาดต้องตอบกลับเป็นข้อความ ไม่ใช่ตัดการเชื่อมต่อ (ไม่งั้นปุ่มในหน้าเว็บจะค้าง)"""
        if not self.allowed():
            return
        try:
            fn()
        except Exception as e:
            traceback.print_exc()
            self.send(500, {"error": f"เกิดข้อผิดพลาด: {e}"})

    def handle_get(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            with open(os.path.join(HERE, "static", "index.html"), "rb") as f:
                return self.send(200, f.read(), "text/html; charset=utf-8")
        with LOCK:
            people, source, error = STATE["people"], STATE["source"], STATE["error"]
        if u.path == "/api/update":
            try:
                return self.send(200, updater.check(updater.UPDATE_REPO))
            except Exception as e:
                return self.send(200, {"current": updater.VERSION, "latest": "", "error": str(e)})
        if u.path == "/api/status":
            return self.send(200, {"source": source, "count": len(people), "error": error})
        if u.path == "/api/search":
            found = data.search(people, q.get("q", ""))
            return self.send(200, {"total": len(found), "items": [
                {"key": p.key, "display": f"{p.prefix}{p.first} {p.last}", "unit": ", ".join(p.units),
                 "position": p.position, "n": len({a.cls for a in p.awards})} for p in found[:50]]})
        if u.path == "/api/person":
            p = people.get(q.get("key", ""))
            return self.send(200, person_view(p)) if p else self.send(404, {"error": "ไม่พบรายชื่อนี้"})
        self.send(404, {"error": "not found"})

    def handle_post(self):
        u = urlparse(self.path)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            if u.path == "/api/upload":
                if length <= 0 or length > MAX_UPLOAD:
                    raise ValueError("ขนาดไฟล์ไม่ถูกต้อง (ต้องไม่เกิน 50 MB)")
                use_uploaded_xlsx(self.rfile.read(length))
                with LOCK:
                    return self.send(200, {"source": STATE["source"], "count": len(STATE["people"]), "error": ""})
            body = json.loads(self.rfile.read(length) or b"{}")
            if u.path == "/api/generate":
                return self.send(200, {"path": generate(body.get("key", ""))})
            if u.path == "/api/update/apply":
                info = updater.check(updater.UPDATE_REPO)
                if not info["url"]:
                    raise ValueError("ไม่มีเวอร์ชันใหม่")
                updater.download_and_run(updater.UPDATE_REPO, info["url"])
                self.send(200, {"ok": True})
                threading.Timer(0.5, lambda: os._exit(0)).start()  # ปิดตัวเองให้ตัวติดตั้งทำงาน
                return
            if u.path == "/api/sheet":
                data.save_sheet_url(body.get("url", ""))
                reload_data()
                with LOCK:
                    return self.send(200, {"source": STATE["source"], "count": len(STATE["people"]),
                                           "error": STATE["error"]})
            if u.path == "/api/reload":
                reload_data()
                with LOCK:
                    return self.send(200, {"source": STATE["source"], "count": len(STATE["people"]),
                                           "error": STATE["error"]})
        except Exception as e:
            return self.send(400, {"error": str(e)})
        self.send(404, {"error": "not found"})


def free_port(start=8765):
    for port in range(start, start + 50):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) != 0:
                return port
    raise RuntimeError("หาพอร์ตว่างไม่ได้")


def main(open_browser=True):
    if os.name == "nt":
        os.system("title โปรแกรมกรอกแบบฟอร์มเครื่องราชฯ - ปิดหน้าต่างนี้เมื่อเลิกใช้")
    print("กำลังโหลดข้อมูล...")
    reload_data()
    print(STATE["error"] or f"{STATE['source']} — {len(STATE['people'])} คน")
    port = free_port()
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://127.0.0.1:{port}/"
    print(f"เปิดโปรแกรมที่ {url}  (ปิดหน้าต่างนี้เพื่อหยุดโปรแกรม)")
    if open_browser:
        webbrowser.open(url)
    server.serve_forever()


if __name__ == "__main__":
    main(open_browser=os.environ.get("NO_BROWSER") != "1")
