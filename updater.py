"""ตรวจ/ติดตั้งเวอร์ชันใหม่จาก GitHub Releases (ทำงานเฉพาะตอนติดตั้งเป็น .exe)"""
import json
import os
import re
import subprocess
import sys
import tempfile
import urllib.request

from version import UPDATE_REPO, VERSION

UA = {"User-Agent": "FormInsignia-updater", "Accept": "application/vnd.github+json"}


def parse_version(s: str) -> tuple:
    m = re.match(r"v?(\d+(?:\.\d+)*)", (s or "").strip())
    return tuple(int(x) for x in m.group(1).split(".")) if m else ()


def is_newer(latest: str, current: str = VERSION) -> bool:
    a, b = parse_version(latest), parse_version(current)
    n = max(len(a), len(b))
    return bool(a) and a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def pick_asset(release: dict, repo: str):
    """เลือกไฟล์ติดตั้ง .exe ที่มาจาก release ของ repo นี้เท่านั้น"""
    prefix = f"https://github.com/{repo}/releases/download/"
    for a in release.get("assets", []):
        url = a.get("browser_download_url", "")
        if url.lower().endswith(".exe") and url.startswith(prefix):
            return url
    return None


def check(repo: str) -> dict:
    """คืน {"current", "latest", "url", "notes"} — latest ว่างถ้าไม่มีอัปเดต"""
    info = {"current": VERSION, "latest": "", "url": "", "notes": ""}
    if not repo or not getattr(sys, "frozen", False):
        return info
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=8) as r:
        rel = json.load(r)
    url = pick_asset(rel, repo)
    if url and is_newer(rel.get("tag_name", "")):
        info.update(latest=rel["tag_name"].lstrip("v"), url=url, notes=(rel.get("body") or "")[:2000])
    return info


def download_and_run(repo: str, url: str):
    """ดาวน์โหลดไฟล์ติดตั้ง แล้วสั่งรันหลังโปรแกรมนี้ปิดไปแล้ว ~3 วินาที (ไฟล์จะได้ไม่ถูกล็อก)"""
    if not url.startswith(f"https://github.com/{repo}/releases/download/"):
        raise ValueError("ลิงก์อัปเดตไม่ถูกต้อง")
    fd, path = tempfile.mkstemp(prefix="FormInsignia-Setup-", suffix=".exe")
    with os.fdopen(fd, "wb") as f, urllib.request.urlopen(
            urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]}), timeout=120) as r:
        while chunk := r.read(1 << 16):
            f.write(chunk)
    subprocess.Popen(launch_command(path), creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW,
                     close_fds=True)


def launch_command(path: str) -> str:
    """ต้องส่งเป็นสตริงเดียว: ถ้าส่งเป็น list Python จะใส่ \\" ซึ่ง cmd อ่านไม่ออก แล้วตัวติดตั้งจะไม่ถูกเรียก"""
    return f'cmd /c "ping -n 4 127.0.0.1 >nul & "{path}" /SILENT /SUPPRESSMSGBOXES /NORESTART"'

