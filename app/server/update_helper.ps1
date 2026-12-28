# CampusView update helper. Started by update_install.py from a copy in <data>\update, never from the program folder.
# Waits for the server to end, installs, starts the server again the way it was started, and puts the old program
# back if anything fails. Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
param([Parameter(Mandatory = $true)][string]$Plan)
$ErrorActionPreference = 'Stop'
# Before any command: a PSModulePath inherited from a PowerShell 7 parent makes 5.1 pick modules it cannot load.
$env:PSModulePath = "$PSHOME\Modules"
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
  $state = [ordered]@{ id = $p.id; from = $p.from; to = $p.to; phase = $phase; code = $code; at = $at; backup = $p.backup }
  $temp = Join-Path $work 'state.json.helper'
  $state | ConvertTo-Json | Set-Content -LiteralPath $temp -Encoding UTF8
  # The server may be reading it at this very moment.
  for ($i = 1; ; $i++) {
    try { Move-Item -LiteralPath $temp -Destination (Join-Path $work 'state.json') -Force; break }
    catch { if ($i -ge 50) { throw }; Start-Sleep -Milliseconds 100 }
  }
}

# Program folders and top-level program files only. runtime\, backups\, databases, keys, certificates and the files
# named when the server was started are never copied, changed or deleted. Links (junctions, symbolic links) are never
# followed. Paths go to .NET as they are: a user folder may hold [ ] ' & and Korean.
$private = '\.(sqlite3|db|key|pem|crt|cer|pfx|p12)(-wal|-shm)?$'
$named = @{}
foreach ($f in @($p.keep)) { if ($f) { $named[$f] = $true } }
$linksBefore = @{}     # links that were there before the update; one that appears during it is taken away again

function Test-Link($item) { [bool]($item.Attributes -band [IO.FileAttributes]::ReparsePoint) }
function Test-Private($item) { ($item -is [IO.FileInfo]) -and ($item.Name -match $private -or $named.ContainsKey($item.FullName)) }
function Get-Entries($folder) { (New-Object IO.DirectoryInfo -ArgumentList $folder).GetFileSystemInfos() }

# A file that a scanner or a closing program still holds is usually free a moment later.
function Invoke-Patiently($action) {
  for ($i = 1; ; $i++) {
    try { & $action; return } catch { if ($i -ge 6) { throw }; Start-Sleep -Seconds 2 }
  }
}
function Copy-One($from, $to) {
  Invoke-Patiently {
    if ([IO.File]::Exists($to)) { [IO.File]::SetAttributes($to, [IO.FileAttributes]::Normal) }
    [IO.File]::Copy($from, $to, $true)
  }
}

# Takes away what the old program did not have. A link is removed as a link: what it points to stays.
function Remove-Extra($item) {
  if (Test-Link $item) {
    if ($linksBefore.ContainsKey($item.FullName)) { return }
    if ($item -is [IO.DirectoryInfo]) { [IO.Directory]::Delete($item.FullName, $false) } else { [IO.File]::Delete($item.FullName) }
  } elseif ($item -is [IO.DirectoryInfo]) {
    foreach ($inside in (Get-Entries $item.FullName)) { Remove-Extra $inside }
    if (@(Get-Entries $item.FullName).Count -eq 0) { [IO.Directory]::Delete($item.FullName, $false) }
  } elseif (-not (Test-Private $item)) {
    Invoke-Patiently { [IO.File]::SetAttributes($item.FullName, [IO.FileAttributes]::Normal); [IO.File]::Delete($item.FullName) }
  }
}

function Copy-Folder($from, $to, $mirror) {
  [IO.Directory]::CreateDirectory($to) | Out-Null
  $had = @{}
  foreach ($item in (Get-Entries $from)) {
    if (Test-Link $item) { if (-not $mirror) { $linksBefore[$item.FullName] = $true }; continue }
    if (Test-Private $item) { continue }
    $had[$item.Name] = $true
    $target = [IO.Path]::Combine($to, $item.Name)
    if ($item -is [IO.DirectoryInfo]) {
      $there = New-Object IO.DirectoryInfo -ArgumentList $target
      if ($there.Exists -and (Test-Link $there)) { continue }
      Copy-Folder $item.FullName $target $mirror
    } else {
      Copy-One $item.FullName $target
    }
  }
  if ($mirror) { foreach ($item in (Get-Entries $to)) { if (-not $had.ContainsKey($item.Name)) { Remove-Extra $item } } }
}

function Copy-Program($from, $to, $mirror) {
  [IO.Directory]::CreateDirectory($to) | Out-Null
  foreach ($d in $programDirs) {
    $source = New-Object IO.DirectoryInfo -ArgumentList ([IO.Path]::Combine($from, $d))
    if (-not $source.Exists) { continue }
    if (Test-Link $source) { if (-not $mirror) { $linksBefore[$source.FullName] = $true }; continue }
    Copy-Folder $source.FullName ([IO.Path]::Combine($to, $d)) $mirror
  }
  foreach ($item in (Get-Entries $from)) {
    if (($item -is [IO.FileInfo]) -and -not (Test-Link $item) -and -not (Test-Private $item)) { Copy-One $item.FullName ([IO.Path]::Combine($to, $item.Name)) }
  }
}

# The copy of the old program is not left lying around once it is not needed.
function Remove-Copy {
  try { if ([IO.Directory]::Exists($previous)) { [IO.Directory]::Delete($previous, $true) } } catch { Write-Log "cleanup: $_" }
}

# Ends a process and everything it started, and returns only when all of it is gone. $mark finds a process whose
# parent has already ended by something only that run has on its command line.
function Stop-Tree($process, $mark) {
  $since = $process.StartTime.AddSeconds(-2)
  $ids = @{}
  $ids[[int]$process.Id] = $true
  $end = (Get-Date).AddSeconds(60)
  while ($true) {
    $all = @(Get-CimInstance Win32_Process | Where-Object { $_.ProcessId -ne $PID -and $_.CreationDate -ge $since })
    do {
      $more = $false
      foreach ($c in $all) {
        $id = [int]$c.ProcessId
        if (-not $ids.ContainsKey($id) -and ($ids.ContainsKey([int]$c.ParentProcessId) -or ($mark -and $c.CommandLine -and $c.CommandLine.Contains($mark)))) {
          $ids[$id] = $true
          $more = $true
        }
      }
    } while ($more)
    $alive = @($all | Where-Object { $ids.ContainsKey([int]$_.ProcessId) })
    if ($alive.Count -eq 0) { return $true }
    if ((Get-Date) -gt $end) { return $false }
    foreach ($c in $alive) { try { Stop-Process -Id $c.ProcessId -Force } catch { } }   # it may have just ended
    Start-Sleep -Milliseconds 500
  }
}

# Starts the server and waits until it says it is ready. A port that is not free yet makes it exit: try again.
$launched = $null      # a server started here that did not come up must be gone before anything is put back
function Stop-Launched {
  if ($script:launched -and -not $script:launched.HasExited) {
    if (-not (Stop-Tree $script:launched $null)) { throw 'the server that was started cannot be ended' }
  }
}

function Start-CampusServer($version) {
  $end = (Get-Date).AddSeconds($p.startSeconds)
  for ($try = 1; $try -le 8 -and (Get-Date) -lt $end; $try++) {
    Remove-Item -LiteralPath $startedFile -Force -ErrorAction SilentlyContinue
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $p.python
    $info.Arguments = $p.arguments
    $info.WorkingDirectory = $p.cwd
    $info.UseShellExecute = $true
    $info.WindowStyle = $p.window
    $server = [System.Diagnostics.Process]::Start($info)
    $script:launched = $server
    while (-not $server.HasExited -and (Get-Date) -lt $end) {
      if (Test-Path -LiteralPath $startedFile) {
        $said = $null
        # It may be half written, or held by a virus scanner: look again in a moment.
        try { $said = Get-Content -LiteralPath $startedFile -Raw | ConvertFrom-Json } catch { }
        if ($said -and $said.version) {
          if ($said.version -eq $version) { Write-Log "server $version is running"; return $true }
          break
        }
      }
      Start-Sleep -Milliseconds 500
    }
    if (-not $server.HasExited) {
      Write-Log "start of $version did not answer"
      Stop-Launched
      return $false
    }
    Write-Log "start attempt $try of $version ended with $($server.ExitCode)"
    if ($server.ExitCode -ne 2) { return $false }   # 2 = the port is still taken; anything else will not get better
    Start-Sleep -Seconds 5
  }
  return $false
}

# Back to the old program (when it was changed), then start it. The data is left as it is.
function Undo-Update($code, $restore) {
  Write-Log "failed: $code"
  try {
    Stop-Launched
    if ($restore) { Copy-Program $previous $p.root $true }
    if (-not (Start-CampusServer $p.from)) { throw 'the previous version did not start' }
    Save-State 'failed' $code
    Remove-Copy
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
    try { Stop-Process -Id $p.pid -Force } catch { Write-Log "stop: $_" }   # it may have ended just now
    if (-not $old.WaitForExit(30000)) { Write-Log 'the old server does not end'; Save-State 'failed' 'stuck'; exit 1 }
  }

  try {
    if (Test-Path -LiteralPath $previous) { Remove-Item -LiteralPath $previous -Recurse -Force }
    Copy-Program $p.root $previous $false
  } catch {
    Write-Log "copy: $_"
    Undo-Update 'copy' $false
    exit 1
  }

  # .NET rather than Get-FileHash, which is a script in a module and not always there.
  $stream = [IO.File]::OpenRead($p.installer)
  try { $hash = [BitConverter]::ToString([Security.Cryptography.SHA256]::Create().ComputeHash($stream)).Replace('-', '').ToLower() }
  finally { $stream.Dispose() }
  if ($hash -ne $p.sha256) { Undo-Update 'checksum' $false; exit 1 }

  $changed = $true
  $info = New-Object System.Diagnostics.ProcessStartInfo
  $info.FileName = $p.installer
  $info.Arguments = '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CURRENTUSER /DIR="{0}" /LOG="{1}"' -f $p.root, (Join-Path $work 'setup.log')
  $info.WorkingDirectory = $work
  $info.UseShellExecute = $false
  $setup = [System.Diagnostics.Process]::Start($info)
  $finished = $setup.WaitForExit([int]$p.setupSeconds * 1000)
  if (-not $finished -or $setup.ExitCode -ne 0) {
    # Nothing is put back while any part of the installer may still be writing.
    if (-not (Stop-Tree $setup (Join-Path $work 'setup.log'))) {
      Write-Log 'the installer cannot be ended'
      Save-State 'failed' 'restore'
      exit 1
    }
  }
  if (-not $finished) { Write-Log 'the installer took too long'; Undo-Update 'installer' $true; exit 1 }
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

# The new version is running: nothing from here on may undo it. Write that down first.
try { Save-State 'done' '' } catch { Write-Log "state: $_" }
# Tidy up.
try { Remove-Item -LiteralPath $p.installer -Force } catch { Write-Log "cleanup: $_" }
Remove-Copy
