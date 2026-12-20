; Codoh's Windows installer, built with Inno Setup 6 by scripts/build_codoh_installer.py (which
; passes /DAppVersion=x.y.z). It installs for the current user only, so no admin rights are
; needed. Your settings and chats (%APPDATA%\Codoh) and shared models (%LOCALAPPDATA%\AbdohSuite\models)
; are kept when you uninstall.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{9F4C2E1A-8D3B-4B7E-A12C-7E6D5F4A3B21}
AppName=Codoh
AppVersion={#AppVersion}
AppVerName=Codoh {#AppVersion}
AppPublisher=Codoh
AppPublisherURL=https://github.com/MohdEssam77/abdoh_the_assistant
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Codoh
UsePreviousAppDir=no
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Codoh-Setup
SetupIconFile=..\build\codoh.ico
UninstallDisplayIcon={app}\Codoh.exe
UninstallDisplayName=Codoh
Compression=lzma2/normal
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=force
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; Flags: unchecked
Name: "startup"; Description: "Start Codoh when I sign in to Windows"

[InstallDelete]
; Clear the previous _internal bundle so moved/updated libraries never leave stale files behind.
; User data (%APPDATA%\Codoh) and shared models (%LOCALAPPDATA%\AbdohSuite\models) stay intact.
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Codoh\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Codoh"; Filename: "{app}\Codoh.exe"; Parameters: "run --show"; Comment: "Codoh, your multi-agent coding workbench"
Name: "{autodesktop}\Codoh"; Filename: "{app}\Codoh.exe"; Parameters: "run --show"; Tasks: desktopicon

[Registry]
; Matches Codoh's own "Start at sign-in" setting (codoh.ui.autostart_config) so it can toggle cleanly.
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Codoh"; ValueData: """{app}\Codoh.exe"" run --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\Codoh.exe"; Parameters: "run --show"; Description: "Start Codoh now"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{sys}\taskkill.exe"; Parameters: "/F /IM Codoh.exe"; Flags: runhidden; RunOnceId: "StopCodoh"
Filename: "{sys}\schtasks.exe"; Parameters: "/Delete /TN Codoh /F"; Flags: runhidden; RunOnceId: "RemoveCodohTask"

[UninstallDelete]
Type: filesandordirs; Name: "{app}"

[Code]
#include "parakeet.iss"

// Close a running Codoh instance before replacing files (never touches Abdoh).
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM Codoh.exe', '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
