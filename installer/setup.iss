; สร้างไฟล์ติดตั้ง: ดับเบิลคลิก build_setup.bat ในโฟลเดอร์หลัก (เลขเวอร์ชันมาจาก version.py)
#define AppName "โปรแกรมกรอกแบบฟอร์มเครื่องราชฯ"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define ExeName "FormInsignia.exe"
#define Src ".."

[Setup]
AppId={{6C2E7A4B-3F1D-4E8B-9A57-2D1F0C9B8E31}
AppName={#AppName}
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\FormInsignia
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#Src}\dist
OutputBaseFilename=FormInsignia-Setup-{#AppVersion}
VersionInfoVersion={#AppVersion}
CloseApplications=yes
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName={#AppName}

[Tasks]
Name: "desktopicon"; Description: "สร้างไอคอนบนหน้าจอ (Desktop)"; GroupDescription: "ไอคอนเพิ่มเติม:"

[Files]
Source: "{#Src}\build\pyi\FormInsignia\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion
Source: "{#Src}\static\*"; DestDir: "{app}\static"; Flags: recursesubdirs ignoreversion
Source: "{#Src}\แบบฟอร์มการได้รับเครื่องราชอิสริยาภรณ์.docx"; DestDir: "{app}"; Flags: ignoreversion
Source: "{#Src}\README.txt"; DestDir: "{app}"; Flags: ignoreversion
; ค่าของแต่ละเครื่อง (ลิงก์ชีต) อยู่ใน config.local.json ซึ่งตัวติดตั้งไม่แตะ
Source: "{#Src}\config.json"; DestDir: "{app}"; Flags: ignoreversion

[Dirs]
Name: "{app}\output"

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"
Name: "{group}\โฟลเดอร์ฟอร์มที่สร้างแล้ว"; Filename: "{app}\output"
Name: "{group}\ถอนการติดตั้ง"; Filename: "{uninstallexe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#ExeName}"; Description: "เปิดโปรแกรมเลย"; Flags: nowait postinstall skipifsilent
; หลังอัปเดตอัตโนมัติ (ติดตั้งแบบ /SILENT) ให้เปิดโปรแกรมกลับมาเอง
Filename: "{app}\{#ExeName}"; WorkingDir: "{app}"; Flags: nowait; Check: WizardSilent

[UninstallDelete]
Type: files; Name: "{app}\INSIGNIA.xlsx"
Type: files; Name: "{app}\config.local.json"
