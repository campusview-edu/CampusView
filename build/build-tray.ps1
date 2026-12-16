<#
  Compiles the tray program (app\tray) with the C# compiler that is part of Windows (.NET Framework 4).

    .\build\build-tray.ps1 -Out C:\temp\CampusTray.exe

  Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less scripts as ANSI.
#>
param([Parameter(Mandatory = $true)][string]$Out)
$ErrorActionPreference = 'Stop'
$Src = Join-Path (Split-Path -Parent $PSScriptRoot) 'app\tray'
$csc = Join-Path $env:windir 'Microsoft.NET\Framework64\v4.0.30319\csc.exe'
if (-not (Test-Path $csc)) { throw "csc.exe not found: $csc" }
& $csc /nologo /target:winexe /optimize+ /warn:4 /nowarn:4014 /codepage:65001 "/out:$Out" "/win32manifest:$Src\app.manifest" "/win32icon:$Src\CampusTray.ico" `
  /r:System.dll /r:System.Core.dll /r:System.Drawing.dll /r:System.Windows.Forms.dll /r:System.Security.dll /r:System.Web.Extensions.dll "$Src\CampusTray.cs"
if ($LASTEXITCODE -ne 0) { throw 'Tray program compile failed' }
