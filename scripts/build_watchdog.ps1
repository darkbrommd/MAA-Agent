param([Parameter(Mandatory)][string]$OutputDirectory)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$vswhere = Join-Path ([Environment]::GetFolderPath("ProgramFilesX86")) "Microsoft Visual Studio\Installer\vswhere.exe"
$vs = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
if (!$vs) { throw "Visual Studio x64 C++ build tools are required for the watchdog." }
Import-Module (Join-Path $vs 'Common7\Tools\Microsoft.VisualStudio.DevShell.dll')
Enter-VsDevShell -VsInstallPath $vs -SkipAutomaticLocation -DevCmdArguments '-arch=x64 -host_arch=x64' | Out-Null
$exe = Join-Path $OutputDirectory "MAA-Watchdog.exe"
$obj = Join-Path $OutputDirectory "watchdog.obj"
& cl.exe /nologo /std:c++17 /W4 /EHsc /MT /O1 /utf-8 "/Fo$obj" "/Fe$exe" (Join-Path $root "app\watchdog.cpp") /link /SUBSYSTEM:WINDOWS /ENTRY:wmainCRTStartup /DELAYLOAD:winhttp.dll winhttp.lib delayimp.lib /DYNAMICBASE /NXCOMPAT | Out-Host
if ($LASTEXITCODE -ne 0 -or !(Test-Path $exe)) { throw "Watchdog build failed." }
