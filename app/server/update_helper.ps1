# CampusView update helper. Started by update_install.py from a copy in <data>\update, never from the program folder.
# Waits for the server to end, installs, starts the server again the way it was started, and puts the old program
# back if anything fails. Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
param([Parameter(Mandatory = $true)][string]$Plan)
$ErrorActionPreference = 'Stop'
$p = Get-Content -LiteralPath $Plan -Raw -Encoding UTF8 | ConvertFrom-Json
$work = $p.work
$previous = Join-Path $work 'previous'
$startedFile = Join-Path $work 'started.json'
$programDirs = 'server', 'dist', 'tools', 'python', 'demo'

function Write-Log($text) {
  try { Add-Content -LiteralPath (Join-Path $work 'update.log') -Value ('{0} {1}' -f (Get-Date -Format 's'), $text) -Encoding UTF8 } catch { }
}

function Save-State($phase, $code) {
  $at = [int][DateTimeOffset]::UtcNow.ToUnixTimeSeconds()
  $state = [ordered]@{ id = $p.id; from = $p.from; to = $p.to; phase = $phase; code = $code; at = $at }
  $temp = Join-Path $work 'state.json.helper'
  $state | ConvertTo-Json | Set-Content -LiteralPath $temp -Encoding UTF8
  # The server may be reading it at this very moment.
  for ($i = 1; ; $i++) {
    try { Move-Item -LiteralPath $temp -Destination (Join-Path $work 'state.json') -Force; break }
    catch { if ($i -ge 50) { throw }; Start-Sleep -Milliseconds 100 }
  }
}

# Program folders and top-level program files only. runtime\, backups\, databases and keys are never read or written.
function Copy-Program($from, $to, $mirror) {
  New-Item -ItemType Directory -Force $to | Out-Null
  foreach ($d in $programDirs) {
    $source = Join-Path $from $d
    if (-not (Test-Path -LiteralPath $source)) { continue }
    $how = '/E'
    if ($mirror) { $how = '/MIR' }
    & "$env:SystemRoot\System32\robocopy.exe" $source (Join-Path $to $d) $how /R:5 /W:2 /NFL /NDL /NJH /NJS /NP | Out-Null
    if ($LASTEXITCODE -ge 8) { throw "robocopy failed ($LASTEXITCODE) for $d" }
  }
  Get-ChildItem -LiteralPath $from -File -Force | Where-Object { $_.Name -notmatch '\.(sqlite3|db|key)(-wal|-shm)?$' } |
    ForEach-Object { Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $to $_.Name) -Force }
}

# Starts the server and waits until it says it is ready. A port that is not free yet makes it exit: try again.
function Start-CampusServer($version) {
  $end = (Get-Date).AddSeconds(180)
  for ($try = 1; $try -le 8 -and (Get-Date) -lt $end; $try++) {
    Remove-Item -LiteralPath $startedFile -Force -ErrorAction SilentlyContinue
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $p.python
    $info.Arguments = $p.arguments
    $info.WorkingDirectory = $p.cwd
    $info.UseShellExecute = $true
    $info.WindowStyle = $p.window
    $server = [System.Diagnostics.Process]::Start($info)
    while (-not $server.HasExited -and (Get-Date) -lt $end) {
      if (Test-Path -LiteralPath $startedFile) {
        $said = Get-Content -LiteralPath $startedFile -Raw | ConvertFrom-Json
        if ($said.version -eq $version) { Write-Log "server $version is running"; return $true }
        break
      }
      Start-Sleep -Milliseconds 500
    }
    if (-not $server.HasExited) {
      & "$env:SystemRoot\System32\taskkill.exe" /T /F /PID $server.Id | Out-Null
      $server.WaitForExit(30000) | Out-Null
      Write-Log "start of $version did not answer"
      return $false
    }
    Write-Log "start attempt $try of $version ended with $($server.ExitCode)"
    if ($server.ExitCode -ne 2) { return $false }   # 2 = the port is still taken; anything else will not get better
    Start-Sleep -Seconds 5
  }
  return $false
}

# Back to the old program (when it was changed), then start it.
function Undo-Update($code, $restore) {
  Write-Log "failed: $code"
  try {
    if ($restore) { Copy-Program $previous $p.root $true }
    if (-not (Start-CampusServer $p.from)) { throw 'the previous version did not start' }
    Save-State 'failed' $code
  } catch {
    Write-Log "restore: $_"
    Save-State 'failed' 'restore'
  }
  try { Remove-Item -LiteralPath $p.installer -Force } catch { }
}

# Nothing has been touched until the server says go; if it gave up, so do we.
Set-Content -LiteralPath (Join-Path $work 'ready') -Value 'ready'
$end = (Get-Date).AddSeconds(60)
while (-not (Test-Path -LiteralPath (Join-Path $work 'go'))) {
  if ((Get-Date) -gt $end) { Write-Log 'no go from the server'; exit 1 }
  Start-Sleep -Milliseconds 200
}

$changed = $false
try {
  $old = Get-Process -Id $p.pid -ErrorAction SilentlyContinue
  if ($old -and -not $old.WaitForExit(60000)) {
    Stop-Process -Id $p.pid -Force
    $old.WaitForExit(30000) | Out-Null
  }

  try {
    if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous -Recurse -Force }
    Copy-Program $p.root $previous $false
  } catch {
    Write-Log "copy: $_"
    Undo-Update 'copy' $false
    exit 1
  }

  $hash = (Get-FileHash -LiteralPath $p.installer -Algorithm SHA256).Hash.ToLower()
  if ($hash -ne $p.sha256) { Undo-Update 'checksum' $false; exit 1 }

  $changed = $true
  $info = New-Object System.Diagnostics.ProcessStartInfo
  $info.FileName = $p.installer
  $info.Arguments = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /DIR="{0}" /LOG="{1}"' -f $p.root, (Join-Path $work 'setup.log')
  $info.WorkingDirectory = $work
  $info.UseShellExecute = $false
  $setup = [System.Diagnostics.Process]::Start($info)
  if (-not $setup.WaitForExit(900000)) {
    & "$env:SystemRoot\System32\taskkill.exe" /T /F /PID $setup.Id | Out-Null
    Undo-Update 'installer' $true
    exit 1
  }
  Write-Log "installer exit code $($setup.ExitCode)"
  if ($setup.ExitCode -ne 0) { Undo-Update 'installer' $true; exit 1 }

  $now = (Get-Content -LiteralPath (Join-Path $p.root 'PACKAGE-INFO.json') -Raw -Encoding UTF8 | ConvertFrom-Json).version
  if ($now -ne $p.to) { Undo-Update 'version' $true; exit 1 }

  if (-not (Start-CampusServer $p.to)) { Undo-Update 'start' $true; exit 1 }
} catch {
  Write-Log "error: $_"
  Undo-Update 'helper_error' $changed
  exit 1
}

# The new version is running: nothing from here on may undo it.
try { Remove-Item -LiteralPath $p.installer -Force } catch { Write-Log "cleanup: $_" }
try { Remove-Item -LiteralPath $previous -Recurse -Force } catch { Write-Log "cleanup: $_" }
Save-State 'done' ''
