param(
    [string]$Python = "",
    [string]$OutputDirectory = "dist\exe"
)

$ErrorActionPreference = "Stop"
$projectRoot = Split-Path -Parent $PSScriptRoot
if ([string]::IsNullOrWhiteSpace($Python)) {
    $Python = Join-Path $projectRoot ".venv\Scripts\python.exe"
}
if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) {
    throw "Build Python was not found: $Python"
}

$version = (Get-Content -LiteralPath (Join-Path $projectRoot "metadata\VERSION") -Raw).Trim()
if ($version -notmatch '^(\d+)\.(\d+)\.(\d+)$') {
    throw "VERSION must use MAJOR.MINOR.PATCH format: $version"
}
$versionTuple = "$($Matches[1]), $($Matches[2]), $($Matches[3]), 0"
$outputRoot = Join-Path $projectRoot $OutputDirectory
$workRoot = Join-Path $projectRoot "dist\pyinstaller-work"
$versionFile = Join-Path $workRoot "version_info.txt"
$iconPath = Join-Path $projectRoot "assets\app_icon.ico"

& $Python -c "from PIL import Image; p=r'$iconPath'; sizes=Image.open(p).info.get('sizes', set()); required={(16,16),(24,24),(32,32),(48,48),(256,256)}; missing=required-set(sizes); assert not missing, f'ICO is missing native sizes: {sorted(missing)}'"
if ($LASTEXITCODE -ne 0) { throw "Application icon validation failed" }

if (Test-Path -LiteralPath $outputRoot) { Remove-Item -LiteralPath $outputRoot -Recurse -Force }
if (Test-Path -LiteralPath $workRoot) { Remove-Item -LiteralPath $workRoot -Recurse -Force }
New-Item -ItemType Directory -Path $outputRoot, $workRoot -Force | Out-Null

@"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($versionTuple), prodvers=($versionTuple), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('080404b0', [
    StringStruct('CompanyName', 'Taylor Yu'),
    StringStruct('FileDescription', 'MAA Agent'),
    StringStruct('FileVersion', '$version.0'),
    StringStruct('InternalName', 'MAA-Agent'),
    StringStruct('LegalCopyright', 'Copyright (c) Taylor Yu'),
    StringStruct('OriginalFilename', 'MAA-Agent.exe'),
    StringStruct('ProductName', 'MAA Agent'),
    StringStruct('ProductVersion', '$version.0')
  ])]), VarFileInfo([VarStruct('Translation', [2052, 1200])])]
)
"@ | Set-Content -LiteralPath $versionFile -Encoding utf8

& $Python -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name "MAA-Agent" `
    --icon $iconPath `
    --add-data "$(Join-Path $projectRoot 'assets');assets" `
    --add-data "$(Join-Path $projectRoot 'app\gui\themes\dark.qss');gui/themes" `
    --add-data "$(Join-Path $projectRoot 'app\gui\themes\light.qss');gui/themes" `
    --version-file $versionFile `
    --paths (Join-Path $projectRoot "app") `
    --distpath $outputRoot `
    --workpath (Join-Path $workRoot "build") `
    --specpath (Join-Path $workRoot "spec") `
    (Join-Path $projectRoot "app\launcher.py")
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed with exit code $LASTEXITCODE" }

$exePath = Join-Path $outputRoot "MAA-Agent.exe"
if (-not (Test-Path -LiteralPath $exePath -PathType Leaf)) {
    throw "PyInstaller did not create $exePath"
}
$archiveListing = & $Python -m PyInstaller.utils.cliutils.archive_viewer $exePath -l
foreach ($requiredTheme in ("dark.qss", "light.qss")) {
    if (-not ($archiveListing -match [regex]::Escape($requiredTheme))) {
        throw "Packaged GUI theme is missing: $requiredTheme"
    }
}
& (Join-Path $PSScriptRoot "build_watchdog.ps1") -OutputDirectory $outputRoot | Out-Host
& $Python (Join-Path $projectRoot "tests/test_native_guard.py") $outputRoot | Out-Host
if ($LASTEXITCODE -ne 0) { throw "Native watchdog tests failed" }
Write-Output $exePath
