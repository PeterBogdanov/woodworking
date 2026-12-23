; Installer for the current user, no administrator rights. Compiled by packaging/build.py, which defines
; AppVersion and Stage (directory with the finished application).

[Setup]
AppId={{A1E08282-9B6A-4CD5-B4B8-9D8C886C06B8}
AppName=boardcam
AppVersion={#AppVersion}
AppVerName=boardcam {#AppVersion}
DefaultDirName={localappdata}\Programs\boardcam
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=boardcam-windows-x86_64-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"

; Files of the previous version are removed first. User data is in %USERPROFILE%\boardcam-data and is never touched.
[InstallDelete]
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\openscad"

[Files]
Source: "{#Stage}\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\boardcam"; Filename: "{app}\python\python.exe"; Parameters: "-I -X utf8 ""{app}\launcher.py"""; WorkingDir: "{app}"
Name: "{autodesktop}\boardcam"; Filename: "{app}\python\python.exe"; Parameters: "-I -X utf8 ""{app}\launcher.py"""; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\python\python.exe"; Parameters: "-I -X utf8 ""{app}\launcher.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,boardcam}"; Flags: nowait postinstall skipifsilent
