<#
  Builds the Windows package (folder + ZIP) and, when Inno Setup is available, setup.exe.

  Examples
    .\build\build.ps1                                  # public sample school
    .\build\build.ps1 -School myschool -Version 1.0.0   # a private school folder (schools\myschool)
    .\build\build.ps1 -PythonDir C:\CampusCCTV\python  # reuse an existing embedded Python (offline)
    .\build\build.ps1 -Test                            # also run a server smoke test

  Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
#>
param(
  [string]$School = 'sample',
  [string]$Version = '0.0.0-dev',
  [string]$PythonDir = '',
  [string]$OutDir = '',
  [switch]$Test,
  [switch]$NoInstaller
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version Latest
$Repo = Split-Path -Parent $PSScriptRoot
if (-not $OutDir) { $OutDir = Join-Path $Repo 'out' }
$SchoolDir = Join-Path $Repo "schools\$School"
foreach ($f in 'school.js', 'data.js', 'seed.json', 'school-logo.png', 'school-plan.png') {
  if (-not (Test-Path (Join-Path $SchoolDir $f))) { throw "Missing $f in $SchoolDir" }
}
$py = Get-Content (Join-Path $PSScriptRoot 'python.json') -Raw | ConvertFrom-Json

# ---- embedded Python -------------------------------------------------------
$Cache = Join-Path $Repo '.cache'
New-Item -ItemType Directory -Force $Cache | Out-Null
if (-not $PythonDir) {
  $zip = Join-Path $Cache ([IO.Path]::GetFileName($py.url))
  if (-not (Test-Path $zip)) {
    Write-Host "Downloading $($py.url)"
    [Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12
    Invoke-WebRequest -Uri $py.url -OutFile $zip -UseBasicParsing
  }
  $hash = (Get-FileHash $zip -Algorithm SHA256).Hash.ToLower()
  if ($hash -ne $py.sha256) { Remove-Item $zip; throw "Python ZIP checksum mismatch: $hash" }
  $PythonDir = Join-Path $Cache "python-$($py.version)"
  if (-not (Test-Path (Join-Path $PythonDir 'python.exe'))) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    [IO.Compression.ZipFile]::ExtractToDirectory($zip, $PythonDir)
  }
}
if (-not (Test-Path (Join-Path $PythonDir 'python.exe'))) { throw "python.exe not found in $PythonDir" }

# ---- stage the package -----------------------------------------------------
$Name = 'CampusView'
$Stage = Join-Path $OutDir $Name
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
foreach ($d in 'dist', 'server', 'tools', 'python') { New-Item -ItemType Directory -Force (Join-Path $Stage $d) | Out-Null }
Copy-Item (Join-Path $Repo 'app\web\*') (Join-Path $Stage 'dist')
New-Item -ItemType Directory -Force (Join-Path $Stage 'dist\props'), (Join-Path $Stage 'dist\fonts') | Out-Null
Copy-Item (Join-Path $Repo 'app\web\fonts\*') (Join-Path $Stage 'dist\fonts')
Copy-Item (Join-Path $Repo 'app\web\props\*') (Join-Path $Stage 'dist\props') -Recurse
foreach ($f in 'school.js', 'data.js', 'school-logo.png', 'school-plan.png') { Copy-Item (Join-Path $SchoolDir $f) (Join-Path $Stage 'dist') }
# Deadline reminders on a teacher's own PC, downloaded from the server.
& (Join-Path $PSScriptRoot 'build-tray.ps1') -Out (Join-Path $Stage 'dist\CampusTray.exe') -Version $Version
Copy-Item (Join-Path $Repo 'app\tray\CampusTray.ico') $Stage
# The server computer opens CampusView with this, without a console window.
& (Join-Path $PSScriptRoot 'build-launcher.ps1') -Out (Join-Path $Stage 'CampusView.exe') -Version $Version
Copy-Item (Join-Path $Repo 'app\server\*.py'), (Join-Path $Repo 'app\server\*.ps1') (Join-Path $Stage 'server')
Copy-Item (Join-Path $SchoolDir 'seed.json') (Join-Path $Stage 'server')
# Optional per-school plan files / branding imported into the DB on first run.
$assets = Join-Path $SchoolDir 'seed-assets.json'
if (Test-Path $assets) { Copy-Item $assets (Join-Path $Stage 'server') }
else { [IO.File]::WriteAllText((Join-Path $Stage 'server\seed-assets.json'), '{"files": [], "branding": null}') }
# Optional staff/administration seed (fictional sample data only; real schools start empty).
$staffSeed = Join-Path $SchoolDir 'staff-seed.json'
if (Test-Path $staffSeed) { Copy-Item $staffSeed (Join-Path $Stage 'server') }
else { [IO.File]::WriteAllText((Join-Path $Stage 'server\staff-seed.json'), '{}') }
# The fictional school for the trial ("demo"): always the public sample, whatever school this package is for.
$DemoDir = Join-Path $Stage 'demo'
New-Item -ItemType Directory -Force (Join-Path $DemoDir 'files') | Out-Null
foreach ($f in 'school.js', 'data.js', 'seed.json', 'staff-seed.json', 'timetable-seed.json', 'demo.json', 'school-logo.png', 'school-plan.png') { Copy-Item (Join-Path $Repo "schools\sample\$f") $DemoDir }
Copy-Item (Join-Path $Repo 'schools\sample\files\*') (Join-Path $DemoDir 'files')
# Optional sample timetable (fictional sample school only; a real school imports its own from NEIS).
$timetableSeed = Join-Path $SchoolDir 'timetable-seed.json'
if (Test-Path $timetableSeed) { Copy-Item $timetableSeed (Join-Path $Stage 'server') }
else { [IO.File]::WriteAllText((Join-Path $Stage 'server\timetable-seed.json'), '{}') }
Copy-Item (Join-Path $Repo 'app\tools\*') (Join-Path $Stage 'tools')
Copy-Item (Join-Path $Repo 'app\launchers\*') $Stage
Copy-Item (Join-Path $PythonDir '*') (Join-Path $Stage 'python') -Recurse
Get-ChildItem (Join-Path $Stage 'python') -Recurse -Include '__pycache__' -Directory | Remove-Item -Recurse -Force

$Python = Join-Path $Stage 'python\python.exe'
# The server reads the seed through upgrade_state (older seeds use the 1.2.7 floor numbers), so check it the same way.
& $Python -X utf8 -B -I -c "import json,sys;sys.path.insert(0,r'$Stage\server');import server;d=json.load(open(r'$Stage\server\seed.json',encoding='utf-8'));sys.exit(0 if server.validate_state(server.upgrade_state(d)) else 1)"
if ($LASTEXITCODE -ne 0) { throw "seed.json of '$School' fails server validation" }
$seed = Get-Content (Join-Path $Stage 'server\seed.json') -Raw -Encoding UTF8 | ConvertFrom-Json

$info = [ordered]@{
  name = $Name; version = $Version; school = $School
  packageDate = (Get-Date -Format 'yyyy-MM-dd')
  sourceRevision = $(try { (git -C $Repo rev-parse --short HEAD 2>$null) } catch { '' })
  cameraCount = @($seed.cameras).Count
  python = "$($py.version) Windows x64 embedded"; runtimeSource = $py.url; runtimeSHA256 = $py.sha256
  containsExistingAccounts = $false
}
$info | ConvertTo-Json | Set-Content (Join-Path $Stage 'PACKAGE-INFO.json') -Encoding UTF8
$sums = Get-ChildItem $Stage -Recurse -File | Sort-Object FullName | ForEach-Object {
  '{0}  {1}' -f (Get-FileHash $_.FullName -Algorithm SHA256).Hash.ToLower(), $_.FullName.Substring($Stage.Length + 1).Replace('\', '/')
}
[IO.File]::WriteAllLines((Join-Path $Stage 'SHA256SUMS.txt'), [string[]]$sums)

# ---- smoke test ------------------------------------------------------------
if ($Test) {
  $db = Join-Path $env:TEMP ("campusview-test-" + [guid]::NewGuid().ToString('N') + '.sqlite3')
  $port = 8799
  $proc = Start-Process -FilePath $Python -ArgumentList @('-X', 'utf8', '-B', (Join-Path $Stage 'server\server.py'), '--host', '127.0.0.1', '--port', $port, '--db', $db) -PassThru -WindowStyle Hidden
  try {
    $ok = $false
    for ($i = 0; $i -lt 30 -and -not $ok; $i++) {
      Start-Sleep -Milliseconds 500
      try {
        $state = Invoke-RestMethod "http://127.0.0.1:$port/api/state" -UseBasicParsing
        $page = Invoke-WebRequest "http://127.0.0.1:$port/" -UseBasicParsing -Headers @{ Cookie = 'campusview_guest=1' }   # past the first-screen login window
        # A visitor who is not signed in must not receive the cameras (default setting).
        $ok = $state.camerasHidden -and (@($state.cameras).Count -eq 0) -and (@($state.structure.buildings).Count -gt 0) -and ($page.Content -match 'school\.js')
        $brand = Invoke-RestMethod "http://127.0.0.1:$port/api/plans/branding" -UseBasicParsing
        if ($null -eq $brand.PSObject.Properties['logo']) { $ok = $false }
        $trial = Invoke-RestMethod "http://127.0.0.1:$port/api/trial/state" -UseBasicParsing
        if (-not $trial.available -or $trial.on) { $ok = $false }
        $staffData = Invoke-RestMethod "http://127.0.0.1:$port/api/staff/data" -UseBasicParsing
        if ($null -eq $staffData.onboarding) { $ok = $false }
        foreach ($asset in 'app.js', 'plans.js', 'ai-school.js', 'place.js', 'guide.js', 'grants.js', 'devices-printer.js', 'devices-map.js', 'access.js', 'staff.js', 'home.js', 'timetable.js', 'swaps.js', 'alerts.js', 'ui.js', 'ui.css', 'trial.js', 'welcome.html', 'welcome.js', 'reminders.js', 'tray.js', 'traychoice.js', 'hours.js', 'minimum.js', 'curriculum.js', 'elective.js', 'rooms.js', 'bookings.js', 'faults.js', 'collect.js', 'homeset.js', 'loans.js', 'proctor.js', 'duties.js', 'handover.js', 'newyear.js', 'maker.js', 'setup.js', 'map3d.js', 'CampusTray.exe', 'lock.html', 'lock.js', 'site-editor.js', 'sync.js', 'props/icons/top/sink.svg', 'form.js', 'fonts/SUIT-Variable.woff2', 'favicon.svg', 'school.js', 'school-ui.js', 'data.js', 'style.css', 'school-logo.png', 'school-plan.png') {
          $r = Invoke-WebRequest "http://127.0.0.1:$port/$asset" -UseBasicParsing
          if ($r.StatusCode -ne 200) { $ok = $false }
        }
      } catch { }
    }
    if (-not $ok) { throw 'Smoke test failed: server did not serve the seed and page' }
    Write-Host 'Smoke test passed'
  } finally {
    Stop-Process -Id $proc.Id -Force -ErrorAction SilentlyContinue
    Start-Sleep -Milliseconds 300
    Get-ChildItem "$db*" -ErrorAction SilentlyContinue | Remove-Item -Force -ErrorAction SilentlyContinue
  }
}

# ---- ZIP -------------------------------------------------------------------
$ZipPath = Join-Path $OutDir "$Name-$Version-$School-win-x64.zip"
if (Test-Path $ZipPath) { Remove-Item $ZipPath }
Add-Type -AssemblyName System.IO.Compression.FileSystem
[IO.Compression.ZipFile]::CreateFromDirectory($Stage, $ZipPath, [IO.Compression.CompressionLevel]::Optimal, $true)
Write-Host "ZIP: $ZipPath"

# ---- setup.exe (Inno Setup) ------------------------------------------------
if (-not $NoInstaller) {
  $iscc = @(
    (Get-Command iscc.exe -ErrorAction SilentlyContinue | ForEach-Object Source),
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
  ) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
  if ($iscc) {
    $numeric = ($Version -replace '[^0-9.].*$', '')
    if ($numeric -notmatch '^\d+(\.\d+){0,3}$') { $numeric = '0.0.0' }
    & $iscc "/DAppVersion=$Version" "/DAppNumericVersion=$numeric" "/DSchool=$School" "/DSourceDir=$Stage" "/DOutputDir=$OutDir" (Join-Path $PSScriptRoot 'installer.iss')
    if ($LASTEXITCODE -ne 0) { throw 'Inno Setup compile failed' }
  } else {
    Write-Warning 'Inno Setup 6 (ISCC.exe) not found: skipped setup.exe. Install it from https://jrsoftware.org/isinfo.php'
  }
}
# A failed optional native call (e.g. git outside a repo) must not fail the CI step.
$global:LASTEXITCODE = 0
