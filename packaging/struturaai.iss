; Instalador do StruturaAI (Inno Setup 6). Gerado por scripts/build_release.py:
;   iscc /DAppVersion=0.1.0 /DDistDir=..\build\dist\StruturaAI packaging\struturaai.iss
; Instala por usuário (sem administrador) em %LOCALAPPDATA%\Programs\StruturaAI.
; Os dados ficam em %LOCALAPPDATA%\StruturaAI e NUNCA são tocados pelo instalador nem pela atualização.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#ifndef DistDir
  #define DistDir "..\build\dist\StruturaAI"
#endif

[Setup]
AppId={{6C1F3A52-6E0B-4D6B-9B7E-5A1E2F7C9D10}
AppName=StruturaAI
AppVersion={#AppVersion}
AppVerName=StruturaAI {#AppVersion}
AppPublisher=Strutura
DefaultDirName={localappdata}\Programs\StruturaAI
DefaultGroupName=StruturaAI
DisableProgramGroupPage=yes
DisableDirPage=auto
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=
OutputDir=..\build\installer
OutputBaseFilename=STRUTURAAI-Setup-{#AppVersion}
SetupIconFile=..\src\struturaai\ui\assets\brand\generated\app.ico
UninstallDisplayIcon={app}\StruturaAI.exe
UninstallDisplayName=StruturaAI
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=no

[Languages]
Name: "ptbr"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar atalho na área de trabalho"; GroupDescription: "Atalhos:"; Flags: unchecked
Name: "startup"; Description: "Abrir o StruturaAI com o Windows (fica na bandeja)"; GroupDescription: "Inicialização:"; Flags: unchecked

[InstallDelete]
; versão nova substitui a pasta do programa inteira (nunca a pasta de dados)
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "{#DistDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\StruturaAI"; Filename: "{app}\StruturaAI.exe"
Name: "{autodesktop}\StruturaAI"; Filename: "{app}\StruturaAI.exe"; Tasks: desktopicon

[Registry]
; mesma chave que o app usa em Configurações > Geral (o usuário pode desligar lá)
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "StruturaAI"; ValueData: """{app}\StruturaAI.exe"" --minimized"; Tasks: startup; Flags: uninsdeletevalue

[Run]
Filename: "{app}\StruturaAI.exe"; Description: "Abrir o StruturaAI"; Flags: nowait postinstall skipifsilent
; atualização silenciosa: reabre o app sozinho
Filename: "{app}\StruturaAI.exe"; Flags: nowait; Check: WizardSilent

[UninstallRun]
Filename: "{cmd}"; Parameters: "/C taskkill /IM StruturaAI.exe /F & taskkill /IM struturaai-core.exe /F"; Flags: runhidden; RunOnceId: "StopApp"

[Code]
var
  KeepData: Boolean;

function OllamaInstalled(): Boolean;
begin
  Result := FileExists(ExpandConstant('{localappdata}\Programs\Ollama\ollama.exe'))
            or FileExists(ExpandConstant('{pf}\Ollama\ollama.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  ErrorCode: Integer;
begin
  if (CurStep = ssDone) and (not WizardSilent) and (not OllamaInstalled()) then
    if MsgBox('O StruturaAI usa o Ollama (gratuito) para a inteligência local, e ele não foi encontrado.' + #13#10 +
              'Deseja abrir a página de download do Ollama?', mbConfirmation, MB_YESNO) = IDYES then
      ShellExec('open', 'https://ollama.com/download/windows', '', '', SW_SHOWNORMAL, ewNoWait, ErrorCode);
end;

function InitializeUninstall(): Boolean;
begin
  KeepData := True;
  if not UninstallSilent then
    KeepData := MsgBox('Manter suas conversas, memória e configurações (pasta de dados)?' + #13#10 +
                       'Escolha "Sim" para poder reinstalar depois sem perder nada.', mbConfirmation, MB_YESNO) = IDYES;
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and (not KeepData) then
    DelTree(ExpandConstant('{localappdata}\StruturaAI'), True, True, True);
end;
