; Instalator Las2Map (Inno Setup 6). Budowa: python tools/build_exe.py
; (wywołuje ISCC z /DAppVersion, /DSrcDir, /DOutDir, /DLicenseTxt).
; Instaluje do folderu użytkownika bez uprawnień administratora, więc aktualizacje
; z programu mogą podmieniać pliki.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SrcDir
  #define SrcDir "..\dist\Las2Map"
#endif
#ifndef OutDir
  #define OutDir "..\dist"
#endif
#ifndef LicenseTxt
  #define LicenseTxt "..\LICENSE"
#endif

[Setup]
AppId={{6B0E2F4C-6D2E-4C1B-9E1A-4C61A5D2B8F7}
AppName=Las2Map
AppVersion={#AppVersion}
AppVerName=Las2Map {#AppVersion}
AppPublisher=Łukasz Kubieniec
AppPublisherURL=https://github.com/facior/Las2Map
AppSupportURL=https://github.com/facior/Las2Map
AppUpdatesURL=https://github.com/facior/Las2Map/releases
AppCopyright=© 2026 Łukasz Kubieniec. Wszelkie prawa zastrzeżone.
VersionInfoVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\Las2Map
DefaultGroupName=Las2Map
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
LicenseFile={#LicenseTxt}
OutputDir={#OutDir}
OutputBaseFilename=Las2Map-{#AppVersion}-setup
SetupIconFile=..\lasmap\gui\assets\lasmap.ico
UninstallDisplayIcon={app}\Las2Map.exe
UninstallDisplayName=Las2Map {#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "desktopicon"; Description: "Skrót na pulpicie"; GroupDescription: "Skróty:"

[InstallDelete]
; stare biblioteki poprzedniej wersji (nowa wersja może mieć inne)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
; "\nazwa" = tylko plik w głównym folderze (bez "\" wykluczyłoby też domyślny plik
; w _internal\lasmap, którego program potrzebuje)
Source: "{#SrcDir}\*"; DestDir: "{app}"; Excludes: "\standard_mapa_zasadnicza.json"; Flags: ignoreversion recursesubdirs createallsubdirs
; plik standardu edytowany przez użytkownika zostaje (nieruszany usuwa [Code] przed instalacją)
Source: "{#SrcDir}\standard_mapa_zasadnicza.json"; DestDir: "{app}"; Flags: onlyifdoesntexist uninsneveruninstall

[Icons]
Name: "{group}\Las2Map"; Filename: "{app}\Las2Map.exe"
Name: "{group}\Instrukcja (README)"; Filename: "{app}\README.md"
Name: "{group}\Odinstaluj Las2Map"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Las2Map"; Filename: "{app}\Las2Map.exe"; Tasks: desktopicon

[Run]
; po cichej aktualizacji z programu Las2Map uruchamia skrypt aktualizacji (update.py)
Filename: "{app}\Las2Map.exe"; Description: "Uruchom Las2Map"; Flags: nowait postinstall skipifsilent

[Code]
procedure CurStepChanged(CurStep: TSetupStep);
var
  Mine, Dflt: String;
begin
  if CurStep = ssInstall then
  begin
    Mine := ExpandConstant('{app}\standard_mapa_zasadnicza.json');
    Dflt := ExpandConstant('{app}\_internal\lasmap\standard_mapa_zasadnicza.json');
    // nieruszany (taki jak domyślny poprzedniej wersji) -> dostanie nową wersję
    if FileExists(Mine) and FileExists(Dflt) then
      if GetSHA1OfFile(Mine) = GetSHA1OfFile(Dflt) then
        DeleteFile(Mine);
  end;
end;
