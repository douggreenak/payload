; Inno Setup script: iscc /DVersion=2.5.0 packaging\windows.iss
[Setup]
AppId={{6E0B2C52-7D0B-4C59-9B5E-5A1E3F2C9D41}
AppName=Payload
AppVersion={#Version}
AppPublisher=Doug Green
AppPublisherURL=https://github.com/douggreenak/payload
DefaultDirName={autopf}\Payload
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
OutputDir=..\dist
OutputBaseFilename=Payload-{#Version}-windows-setup
SetupIconFile=..\assets\icon.ico
UninstallDisplayIcon={app}\Payload.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=force

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"

[InstallDelete]
; Leftovers from the 1.x browser-based version.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Payload\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Payload"; Filename: "{app}\Payload.exe"
Name: "{autodesktop}\Payload"; Filename: "{app}\Payload.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\Payload.exe"; Description: "Start Payload"; Flags: nowait postinstall skipifsilent
