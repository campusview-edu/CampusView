<#
  Compiles CampusView.exe (app\launcher), which starts the server without a console window, with the C# compiler
  that is part of Windows (.NET Framework 4). A warning fails the build.

    .\build\build-launcher.ps1 -Out C:\temp\CampusView.exe -Version 1.2.16

  Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
#>
param([Parameter(Mandatory = $true)][string]$Out, [string]$Version = '0.0.0-dev')
$ErrorActionPreference = 'Stop'
$Repo = Split-Path -Parent $PSScriptRoot
$Src = Join-Path $Repo 'app\launcher'
$csc = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw "csc.exe not found: $csc" }
$m = [regex]::Match($Version, '^(\d+)\.(\d+)\.(\d+)')
$numeric = if ($m.Success) { "$($m.Groups[1].Value).$($m.Groups[2].Value).$($m.Groups[3].Value).0" } else { '0.0.0.0' }
$info = Join-Path ([IO.Path]::GetTempPath()) ("CampusView-BuildInfo-" + [guid]::NewGuid().ToString('N') + '.cs')
$text = "[assembly: System.Reflection.AssemblyFileVersion(`"$numeric`")]`r`n[assembly: System.Reflection.AssemblyVersion(`"$numeric`")]`r`n"
[IO.File]::WriteAllText($info, $text, (New-Object Text.UTF8Encoding $false))
& $csc /nologo /target:winexe /optimize+ /warn:4 /warnaserror+ /nowarn:4014 /codepage:65001 "/out:$Out" "/win32manifest:$Src\app.manifest" "/win32icon:$Repo\app\tray\CampusTray.ico" `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Web.Extensions.dll "$Src\CampusView.cs" "$info"
$code = $LASTEXITCODE
Remove-Item $info -ErrorAction SilentlyContinue
if ($code -ne 0) { throw 'CampusView.exe compile failed' }
