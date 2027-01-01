; Installer di Atlante per Windows (Inno Setup 6.3 o successivo).
; Lo compila tools/build-desktop.ps1, che passa Versione e Origine (la cartella con i file pronti).
; Installa per il solo utente, senza diritti di amministratore. Con /ALLUSERS installa per tutti.

#ifndef Versione
  #error Manca la versione: usare tools/build-desktop.ps1
#endif

[Setup]
; Identifica Atlante negli aggiornamenti: non va mai cambiato.
AppId={{6B0E4C52-9A3D-4F17-8C1E-2D5F7A90B3E4}
AppName=Atlante
AppVersion={#Versione}
AppVerName=Atlante {#Versione}
AppPublisher=Martini Multimedia s.a.s.
AppPublisherURL=https://inalto.github.io/atlante/
AppSupportURL=https://github.com/inalto/atlante/wiki
AppUpdatesURL=https://github.com/inalto/atlante/releases/latest
VersionInfoVersion={#Versione}
VersionInfoProductName=Atlante
VersionInfoDescription=Installazione di Atlante
DefaultDirName={autopf}\Atlante
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=commandline
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
; Lo crea Atlante quando e' aperto (desktop.rs): installer e disinstallazione chiedono di chiuderlo.
AppMutex=AtlanteInEsecuzione
CloseApplications=no
WizardStyle=modern
SetupIconFile=atlante.ico
UninstallDisplayIcon={app}\atlante.exe
UninstallDisplayName=Atlante
Compression=lzma2/max
SolidCompression=yes
OutputDir={#Uscita}
OutputBaseFilename=atlante-{#Versione}-windows-x86_64-setup

[Languages]
Name: "it"; MessagesFile: "compiler:Languages\Italian.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

; I dati anatomici sono gia' dentro atlante.exe: atlante.pack qui non serve.
[Files]
Source: "{#Origine}\*"; DestDir: "{app}"; Excludes: "atlante.pack"; Flags: ignoreversion recursesubdirs

[Icons]
Name: "{autoprograms}\Atlante"; Filename: "{app}\atlante.exe"; Comment: "Atlante 3D di anatomia e cinesiologia"
Name: "{autodesktop}\Atlante"; Filename: "{app}\atlante.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\atlante.exe"; Description: "{cm:LaunchProgram,Atlante}"; Flags: nowait postinstall skipifsilent
