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
Name: "{group}\CampusView 현황판"; Filename: "{app}\CampusView.exe"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\문제 해결용 - 검은 창으로 켜기 (이 PC에서만)"; Filename: "{app}\01-Start-Local.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\문제 해결용 - 검은 창으로 켜기 (다른 PC 접속)"; Filename: "{app}\02-Start-LAN.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\자료 백업"; Filename: "{app}\03-Backup.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\백업 되돌리기"; Filename: "{app}\05-Restore.cmd"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"
Name: "{group}\사용설명서"; Filename: "{app}\MANUAL-KO.html"
Name: "{group}\설치·운영 안내"; Filename: "{app}\INSTALL-KO.txt"
Name: "{group}\CampusView 제거"; Filename: "{uninstallexe}"
Name: "{autodesktop}\CampusView 현황판"; Filename: "{app}\CampusView.exe"; WorkingDir: "{app}"; IconFilename: "{app}\CampusTray.ico"; Tasks: desktopicon

; 1.2.15까지의 시작 메뉴 항목. 새 이름과 나란히 남으면 어느 것을 눌러야 할지 모릅니다.
[InstallDelete]
Type: files; Name: "{group}\현황판 시작 (이 PC에서만).lnk"
Type: files; Name: "{group}\현황판 시작 (학교망 공유).lnk"
Type: files; Name: "{group}\현황판 열기 (브라우저).lnk"

[INI]
Filename: "{app}\Open-CampusView.url"; Section: "InternetShortcut"; Key: "URL"; String: "http://localhost:8766/"

[UninstallDelete]
Type: files; Name: "{app}\Open-CampusView.url"

[Run]
Filename: "{app}\MANUAL-KO.html"; Description: "사용설명서 열기"; Flags: postinstall shellexec skipifsilent unchecked
Filename: "{app}\CampusView.exe"; Description: "지금 현황판 시작하기"; WorkingDir: "{app}"; Flags: postinstall skipifsilent nowait

[UninstallRun]
; 켜져 있으면 끄고 지웁니다(서버도 함께 꺼집니다).
Filename: "{app}\CampusView.exe"; Parameters: "--quit"; Flags: runhidden waituntilterminated skipifdoesntexist; RunOnceId: "QuitCampusView"

[Messages]
#if FileExists(AddBackslash(CompilerPath) + "Languages\Korean.isl")
ko.FinishedLabel=설치가 끝났습니다. 바탕화면이나 시작 메뉴의 「CampusView 현황판」을 누르면 화면이 열립니다. 끄거나 다른 PC의 접속을 허용하려면 시계 옆 아이콘을 오른쪽 클릭하세요.%n%n편집 자료와 관리자 계정은 설치 폴더의 runtime 폴더에 저장되며, 프로그램을 제거해도 지워지지 않습니다.
#endif

[Code]
// 설치·업데이트 전에 켜져 있는 CampusView를 닫습니다(다른 폴더에서 켠 예전 현황판 포함).
// 먼저 CampusView.exe에 끄라고 하고(--quit), 그래도 남으면 끝냅니다. 그다음 python.exe 가운데 명령줄에 server\server.py가 있고
// 그 python 폴더 옆에 PACKAGE-INFO.json이 있는 것만 닫습니다.
// 닫기 전에 이 설치 폴더({app})에서 다른 PC의 접속을 받는 서버(--host 0.0.0.0)가 있었으면 10으로 끝나고, 새 프로그램도 접속을 허용한 채로 시작합니다.
function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  Script, Setting, App: String;
begin
  // PowerShell의 '...' 안에 넣습니다. 둥근 작은따옴표도 PowerShell에서는 따옴표입니다.
  App := ExpandConstant('{app}');
  StringChangeEx(App, '''', '''''', True);
  StringChangeEx(App, #$2018, #$2018#$2018, True);
  StringChangeEx(App, #$2019, #$2019#$2019, True);
  StringChangeEx(App, #$201A, #$201A#$201A, True);
  StringChangeEx(App, #$201B, #$201B#$201B, True);
  // PSModulePath를 비워 두지 않으면 PowerShell 7에서 설치 파일을 실행했을 때 Get-CimInstance를 부르지 못합니다.
  Script := '$env:PSModulePath = $PSHOME + ''\Modules''; ' +
    '$app = ''' + App + '''; ' +
    '$all = @(Get-CimInstance Win32_Process); ' +
    '$servers = @($all | Where-Object { $_.Name -eq ''python.exe'' -and $_.CommandLine -match ''server[\\/]+server\.py'' -and $_.ExecutablePath -and ' +
    '(Test-Path -LiteralPath (Join-Path (Split-Path (Split-Path $_.ExecutablePath)) ''PACKAGE-INFO.json'')) }); ' +
    '$lan = @($servers | Where-Object { $_.ExecutablePath -eq ($app + ''\python\python.exe'') -and $_.CommandLine -match ''--host[=\s]+0\.0\.0\.0'' }).Count; ' +
    '$launchers = @($all | Where-Object { $_.Name -eq ''CampusView.exe'' -and $_.ExecutablePath -and ' +
    '(Test-Path -LiteralPath (Join-Path (Split-Path $_.ExecutablePath) ''PACKAGE-INFO.json'')) }); ' +
    '$launchers | ForEach-Object { try { [Diagnostics.Process]::Start($_.ExecutablePath, ''--quit'').WaitForExit(20000) | Out-Null } catch { } }; ' +
    // 기다리는 사이에 끝난 프로세스의 번호를 다른 프로그램이 받았을 수 있습니다. 손잡이를 쥔 뒤 다시 물어 같은 것만 끝냅니다.
    '@($launchers) + @($servers) | ForEach-Object { try { $held = [Diagnostics.Process]::GetProcessById($_.ProcessId); $null = $held.Handle; ' +
    '$now = Get-CimInstance Win32_Process -Filter (''ProcessId='' + $_.ProcessId); ' +
    'if ($now -and $now.ExecutablePath -eq $_.ExecutablePath -and $now.CreationDate -eq $_.CreationDate) { $held.Kill() } } catch { } }; ' +
    'if ($lan) { exit 10 }';
  if Exec(ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe'), '-NoProfile -NonInteractive -ExecutionPolicy Bypass -Command "' + Script + '"',
    '', SW_HIDE, ewWaitUntilTerminated, ResultCode) and (ResultCode = 10) then
  begin
    Setting := ExpandConstant('{app}\runtime\launcher.ini');
    if not FileExists(Setting) and ForceDirectories(ExtractFilePath(Setting)) then
      SaveStringToFile(Setting, 'lan=1' + #13#10, False);
  end;
  Result := '';
end;
