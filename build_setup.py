"""สร้างไฟล์ติดตั้ง dist/FormInsignia-Setup-<เวอร์ชัน>.exe
   ใช้:  python build_setup.py            สร้างอย่างเดียว
         python build_setup.py --release  สร้าง + อัปขึ้น GitHub Releases (ต้องมี gh และตั้ง UPDATE_REPO ใน version.py)"""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from version import UPDATE_REPO, VERSION  # noqa: E402


def iscc():
    for base in (os.environ.get("LOCALAPPDATA", ""), os.environ.get("ProgramFiles(x86)", ""),
                 os.environ.get("ProgramFiles", "")):
        p = os.path.join(base, "Programs" if base == os.environ.get("LOCALAPPDATA") else "",
                         "Inno Setup 6", "ISCC.exe")
        if os.path.exists(p):
            return p
    sys.exit("ไม่พบ Inno Setup 6 — ติดตั้งด้วย: winget install JRSoftware.InnoSetup")


def run(*cmd):
    print(">", " ".join(cmd))
    subprocess.run(cmd, cwd=HERE, check=True)


def main():
    run(sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--console", "--log-level", "WARN",
        "--name", "FormInsignia", "--distpath", "build/pyi", "--workpath", "build/work",
        "--specpath", "build", "app.py")
    run(iscc(), "/Qp", f"/DAppVersion={VERSION}", "installer/setup.iss")
    out = os.path.join(HERE, "dist", f"FormInsignia-Setup-{VERSION}.exe")
    print("\nเสร็จแล้ว:", out)
    if "--release" in sys.argv:
        repo = UPDATE_REPO
        if not repo:
            sys.exit("ยังไม่ได้ตั้ง UPDATE_REPO ใน version.py")
        run("gh", "release", "create", f"v{VERSION}", out, "--repo", repo,
            "--title", f"v{VERSION}", "--notes", f"เวอร์ชัน {VERSION}")


if __name__ == "__main__":
    main()
