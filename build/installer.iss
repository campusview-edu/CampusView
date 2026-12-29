; CampusView 설치 마법사 (Inno Setup 6). build.ps1이 /D 옵션으로 값을 넘깁니다.
; 이 파일은 UTF-8(BOM 포함)로 저장해야 한글이 깨지지 않습니다.
#ifndef AppVersion
  #define AppVersion "0.0.0-dev"
#endif
#ifndef AppNumericVersion
  #define AppNumericVersion "0.0.0"
#endif
#ifndef School
  #define School "sample"
#endif
#ifndef SourceDir
  #define SourceDir "..\out\CampusView"
#endif
#ifndef OutputDir
  #define OutputDir "..\out"
#endif

[Setup]
AppId={{6F1B6C1E-4C2A-4E43-9C55-2E1C7A0B8D41}
AppName=CampusView 학교 CCTV·정보화기기 현황판
AppVersion={#AppVersion}
VersionInfoVersion={#AppNumericVersion}
AppPublisher=CampusView
; runtime\campus.sqlite3에 쓰기가 필요하므로 Program Files가 아닌 사용자 폴더에 설치합니다.
PrivilegesRequired=lowest
DefaultDirName={autopf}\CampusView
DefaultGroupName=CampusView
DisableProgramGroupPage=yes
OutputDir={#OutputDir}
OutputBaseFilename=CampusView-Setup-{#AppVersion}-{#School}
SourceDir={#SourceDir}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
UninstallDisplayName=CampusView 현황판
SetupIconFile=CampusTray.ico
UninstallDisplayIcon={app}\CampusTray.ico
CloseApplications=yes

[Languages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\Korean.isl")
Name: "ko"; MessagesFile: "compiler:Languages\Korean.isl"
#else
Name: "en"; MessagesFile: "compiler:Default.isl"
#endif

[Tasks]
Name: "desktopicon"; Description: "바탕화면 바로가기 만들기"; GroupDescription: "추가 작업:"

[Files]
; 설치·업데이트 시 runtime\(관리자 계정·편집 자료)과 backups\는 건드리지 않습니다.
Source: "*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "runtime\*,backups\*"

[Icons]
Name: "{group}\현황판 시작 (이 PC에서만)"; Filename: "{app}\01-Start-Local.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\현황판 시작 (학교망 공유)"; Filename: "{app}\02-Start-LAN.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\자료 백업"; Filename: "{app}\03-Backup.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\백업 되돌리기"; Filename: "{app}\05-Restore.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\사용설명서"; Filename: "{app}\MANUAL-KO.html"
Name: "{group}\설치·운영 안내"; Filename: "{app}\INSTALL-KO.txt"
Name: "{group}\현황판 열기 (브라우저)"; Filename: "{app}\Open-CampusView.url"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\CampusView 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CampusView 현황판"; Filename: "{app}\01-Start-Local.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"; Tasks: desktopicon

[INI]
Filename: "{app}\Open-CampusView.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:8766/"

[UninstallDelete]
Type: files; Name: "{app}\Open-CampusView.url"

[Run]
Filename: "{app}\MANUAL-KO.html"; Description: "사용설명서 열기"; Flags: postinstall shellexec skipifsilent unchecked
Filename: "{app}\01-Start-Local.cmd"; Description: "지금 현황판 시작하기"; WorkingDir: "{app}"; Flags: postinstall shellexec skipifsilent nowait

[Messages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\Korean.isl")
ko.FinishedLabel=설치가 끝났습니다. 현황판을 시작한 뒤 브라우저에서 http://localhost:8766/ 에 접속하세요.%n%n편집 자료와 관리자 계정은 설치 폴더의 runtime 폴더에 저장되며, 프로그램을 제거해도 지워지지 않습니다.
#endif

[Code]
// 설치·업데이트 전에 켜져 있는 CampusView 서버를 닫습니다(다른 폴더에서 켠 예전 현황판 포함).
// python.exe 가운데 명령줄에 server\server.py가 있고, 그 python 폴더 옆에 PACKAGE-INFO.json이 있는 것만 닫습니다.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Script: String;
begin
  Script := 'Get-CimInstance Win32_Process | Where-Object { $_.Name -eq ''python.exe'' -and $_.CommandLine -like ''*server\server.py*'' -and $_.ExecutablePath -and ' +
    '(Test-Path (Join-Path (Split-Path (Split-Path $_.ExecutablePath)) ''PACKAGE-INFO.json'')) } | ' +
    'ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }';
  Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Script + '"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode);
  Result := '';
end;
