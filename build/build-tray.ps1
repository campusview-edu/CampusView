<#
  Compiles the tray program (app\tray) with the C# compiler that is part of Windows (.NET Framework 4).

    .\build\build-tray.ps1 -Out C:\temp\CampusTray.exe -Version 1.2.8

  The version goes into a generated BuildInfo file (and the file version), so the tray can tell
  whether the school server offers a newer copy. 0.0.0 builds never replace themselves.

  Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
#>
param([Parameter(Mandatory = $true)][string]$Out, [string]$Version = '0.0.0-dev')
$ErrorActionPreference = 'Stop'
$Src = Join-Path (Split-Path -Parent $PSScriptRoot) 'app\tray'
$csc = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw "csc.exe not found: $csc" }
$m = [regex]::Match($Version, '^(\d+)\.(\d+)\.(\d+)')
$numeric = if ($m.Success) { "$($m.Groups[1].Value).$($m.Groups[2].Value).$($m.Groups[3].Value).0" } else { '0.0.0.0' }
$info = Join-Path ([IO.Path]::GetTempPath()) ("CampusTray-BuildInfo-" + [guid]::NewGuid().ToString('N') + '.cs')
$text = "[assembly: System.Reflection.AssemblyFileVersion(`"$numeric`")]`r`n[assembly: System.Reflection.AssemblyVersion(`"$numeric`")]`r`nnamespace CampusTray { static class BuildInfo { public const string Version = `"$($Version -replace '[^0-9A-Za-z.\-]', '')`"; } }`r`n"
[IO.File]::WriteAllText($info, $text, (New-Object Text.UTF8Encoding $false))
& $csc /nologo /target:winexe /optimize+ /warn:4 /nowarn:4014 /codepage:65001 "/out:$Out" "/win32manifest:$Src\app.manifest" "/win32icon:$Src\CampusTray.ico" `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Security.dll /r:System.Web.Extensions.dll /r:System.Management.dll "$Src\CampusTray.cs" "$Src\Training.cs" "$Src\Pc.cs" "$info"
$code = $LASTEXITCODE
Remove-Item $info -ErrorAction SilentlyContinue
if ($code -ne 0) { throw 'Tray program compile failed' }
