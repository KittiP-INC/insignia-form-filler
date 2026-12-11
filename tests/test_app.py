import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import request_allowed


def test_request_allowed():
    assert request_allowed("127.0.0.1:8765", None, 8765)
    assert request_allowed("127.0.0.1:8765", "http://127.0.0.1:8765", 8765)
    assert not request_allowed("evil.example:8765", None, 8765)          # DNS rebinding
    assert not request_allowed("127.0.0.1:8765", "https://evil.example", 8765)  # cross-site POST
    assert not request_allowed(None, None, 8765)


import http.client
import json
import threading

import pytest

import app


@pytest.fixture
def server():
    srv = app.ThreadingHTTPServer(("127.0.0.1", 0), app.Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield srv.server_port
    srv.shutdown()


def call(port, method, path, body=None, headers=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    c.request(method, path, body=body, headers={"Host": f"127.0.0.1:{port}", **(headers or {})})
    r = c.getresponse()
    return r.status, json.loads(r.read() or b"{}")


def test_get_error_returns_json(server, monkeypatch):
    monkeypatch.setitem(app.STATE, "people", {"k": object()})
    monkeypatch.setattr(app, "person_view", lambda p: 1 / 0)
    status, body = call(server, "GET", "/api/person?key=k")
    assert status == 500 and "error" in body


def test_bad_content_length_returns_json(server):
    status, body = call(server, "POST", "/api/generate", body=b"{}", headers={"Content-Length": "abc"})
    assert status == 400 and "error" in body


def test_upload_rejects_non_xlsx(server):
    status, body = call(server, "POST", "/api/upload", body=b"hello",
                        headers={"Content-Type": "application/octet-stream"})
    assert status == 400 and "Excel" in body["error"]


def test_upload_valid_xlsx_replaces_data(server, tmp_path, monkeypatch):
    src = os.path.join(app.HERE, "INSIGNIA.xlsx")
    if not os.path.exists(src):
        pytest.skip("ไม่มีไฟล์ตัวอย่าง")
    monkeypatch.setattr(app, "HERE", str(tmp_path))
    monkeypatch.setattr(app.data, "load_config", lambda: {"sheet_name": "ขรกAll", "fallback_xlsx": "INSIGNIA.xlsx"})
    with open(src, "rb") as f:
        content = f.read()
    status, body = call(server, "POST", "/api/upload", body=content)
    assert status == 200 and body["count"] > 0, body
    assert (tmp_path / "INSIGNIA.xlsx").read_bytes() == content


def test_version_compare():
    import updater
    assert updater.is_newer("v1.0.1", "1.0.0")
    assert updater.is_newer("1.1", "1.0.9")
    assert not updater.is_newer("v1.0.0", "1.0")
    assert not updater.is_newer("v0.9.9", "1.0.0")
    assert not updater.is_newer("latest", "1.0.0")


def test_pick_asset_only_from_own_repo():
    import updater
    rel = {"assets": [{"browser_download_url": "https://evil.example/x.exe"},
                      {"browser_download_url": "https://github.com/a/b/releases/download/v1/notes.txt"},
                      {"browser_download_url": "https://github.com/a/b/releases/download/v1/Setup.exe"}]}
    assert updater.pick_asset(rel, "a/b") == "https://github.com/a/b/releases/download/v1/Setup.exe"
    assert updater.pick_asset(rel, "x/y") is None


def test_update_check_disabled_when_not_frozen(server):
    status, body = call(server, "GET", "/api/update")
    assert status == 200 and body["latest"] == "" and body["current"]


def test_page_script_is_valid_javascript(tmp_path):
    """สคริปต์ในหน้าเว็บพังทั้งหน้าถ้ามี syntax error (เช่น ขึ้นบรรทัดใหม่กลาง string)"""
    import re
    import shutil
    import subprocess
    node = shutil.which("node")
    if not node:
        pytest.skip("ไม่มี node")
    html = open(os.path.join(app.HERE, "static", "index.html"), encoding="utf-8").read()
    js = tmp_path / "page.js"
    js.write_text("\n".join(re.findall(r"<script>(.*?)</script>", html, re.S)), encoding="utf-8")
    r = subprocess.run([node, "--check", str(js)], capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr


def test_update_launch_command_runs_target(tmp_path):
    """คำสั่งที่ใช้เรียกตัวติดตั้งต้องรันได้จริงผ่าน cmd (เคยพังเพราะการใส่เครื่องหมายคำพูด)"""
    import subprocess
    import updater
    bat = tmp_path / "fake setup.bat"
    proof = tmp_path / "proof.txt"
    bat.write_text(f'@echo %* > "{proof}"\n', encoding="ascii")
    subprocess.run(updater.launch_command(str(bat)).replace("-n 4", "-n 1"), timeout=30)
    assert "/SILENT" in proof.read_text()
