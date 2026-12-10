[Setup]
AppName=SmithPy
AppVersion=1.0
AppPublisher=UFPA - Faculdade de Engenharia Elétrica e Biomédica
AppPublisherURL=https://www.ufpa.br
DefaultDirName={autopf}\SmithPy
DefaultGroupName=SmithPy
OutputDir=installer_output
OutputBaseFilename=SmithPy_Setup
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\SmithPy.exe
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na Área de Trabalho"; GroupDescription: "Ícones adicionais:"

[Files]
Source: "dist\SmithPy\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SmithPy"; Filename: "{app}\SmithPy.exe"; WorkingDir: "{app}"
Name: "{group}\Desinstalar SmithPy"; Filename: "{uninstallexe}"
Name: "{autodesktop}\SmithPy"; Filename: "{app}\SmithPy.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\SmithPy.exe"; Description: "Iniciar SmithPy"; Flags: nowait postinstall skipifsilent
