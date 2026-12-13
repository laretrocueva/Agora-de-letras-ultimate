; =============================================================================
; Ágora de Letras Ultimate — Inno Setup 6 Windows Installer Script
; Design by Plodi
; =============================================================================

#define MyAppName "Ágora de Letras Ultimate"
#define MyAppVersion "1.0.1"
#define MyAppPublisher "Design by Plodi"
#define MyAppExeName "AgoraDeLetrasUltimate.exe"

[Setup]
AppId={{8D4F6A2E-5C1B-4B9E-9A37-4E81C6A9D201}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} v{#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\AgoraDeLetrasUltimate
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
LicenseFile=..\LICENSE
OutputDir=..\releases
OutputBaseFilename=AgoraDeLetrasUltimate-v{#MyAppVersion}-Setup
SetupIconFile=..\assets\agora_logo.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
UninstallDisplayName={#MyAppName}
WizardStyle=modern
WizardImageFile=wizard_banner.bmp
WizardSmallImageFile=wizard_small.bmp
Compression=lzma2/max
SolidCompression=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ChangesAssociations=yes
DisableProgramGroupPage=yes
CloseApplications=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"
Name: "assoc_ebooks"; Description: "Asociar libros electrónicos (.epub, .mobi, .azw3, .fb2) con Ágora de Letras Ultimate"; GroupDescription: "Asociación de archivos:"; Flags: unchecked
Name: "assoc_comics"; Description: "Asociar cómics y manga (.cbr, .cbz, .cb7, .cbt) con Ágora de Letras Ultimate"; GroupDescription: "Asociación de archivos:"; Flags: unchecked

[Files]
Source: "..\dist\AgoraDeLetrasUltimate\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; IconFilename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Registry]
; Optional per-user / per-machine file associations (cleaned automatically on uninstall)
Root: HKA; Subkey: "Software\Classes\AgoraDeLetrasUltimate.Book"; ValueType: string; ValueName: ""; ValueData: "Libro de Ágora de Letras Ultimate"; Flags: uninsdeletekey; Tasks: assoc_ebooks assoc_comics
Root: HKA; Subkey: "Software\Classes\AgoraDeLetrasUltimate.Book\DefaultIcon"; ValueType: string; ValueName: ""; ValueData: "{app}\{#MyAppExeName},0"; Tasks: assoc_ebooks assoc_comics
Root: HKA; Subkey: "Software\Classes\AgoraDeLetrasUltimate.Book\shell\open\command"; ValueType: string; ValueName: ""; ValueData: """{app}\{#MyAppExeName}"" ""%1"""; Tasks: assoc_ebooks assoc_comics

; eBooks
Root: HKA; Subkey: "Software\Classes\.epub"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_ebooks
Root: HKA; Subkey: "Software\Classes\.mobi"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_ebooks
Root: HKA; Subkey: "Software\Classes\.azw3"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_ebooks
Root: HKA; Subkey: "Software\Classes\.fb2";  ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_ebooks

; Comics
Root: HKA; Subkey: "Software\Classes\.cbr"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_comics
Root: HKA; Subkey: "Software\Classes\.cbz"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_comics
Root: HKA; Subkey: "Software\Classes\.cb7"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_comics
Root: HKA; Subkey: "Software\Classes\.cbt"; ValueType: string; ValueName: ""; ValueData: "AgoraDeLetrasUltimate.Book"; Flags: uninsdeletevalue; Tasks: assoc_comics

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
