param(
    [string]$SdkUrl = "https://download.linphone.org/releases/windows/sdk/linphone-sdk-win64-5.3.110.zip",
    [string]$Version = "1.2.38"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$Work = Join-Path $Root "build\win-sdk"
$SdkZip = Join-Path $Work "linphone-sdk.zip"
$SdkExtract = Join-Path $Work "extracted"

New-Item -ItemType Directory -Force -Path $Work | Out-Null

if (-not (Test-Path $SdkZip)) {
    Write-Host "=== Downloading liblinphone Windows x64 SDK ==="
    curl.exe -fsSL --retry 3 -o $SdkZip $SdkUrl
    if ($LASTEXITCODE -ne 0) { throw "Failed to download SDK from $SdkUrl" }
}

if (-not (Test-Path $SdkExtract)) {
    Write-Host "=== Extracting SDK ==="
    New-Item -ItemType Directory -Force -Path $SdkExtract | Out-Null
    tar.exe -xf $SdkZip -C $SdkExtract
    if ($LASTEXITCODE -ne 0) {
        Expand-Archive -Path $SdkZip -DestinationPath $SdkExtract -Force
    }
}

$CoreHeader = Get-ChildItem -Path $SdkExtract -Recurse -Filter "core.h" | Where-Object { $_.Directory.Name -eq "linphone" } | Select-Object -First 1
if (-not $CoreHeader) {
    throw "Could not locate include/linphone/core.h in extracted SDK!"
}
$SdkRoot = Split-Path (Split-Path $CoreHeader.Directory.FullName -Parent) -Parent
Write-Host "Detected LINPHONE_SDK_DIR = $SdkRoot"

Write-Host "=== Building zphone_engine.dll via CMake ==="
$EngineBuild = Join-Path $Root "engine\build"
$DredFlag = if ($env:ZPHONE_OPUS_DRED -eq "1") { "-DZPHONE_OPUS_DRED=ON" } else { "-DZPHONE_OPUS_DRED=OFF" }
cmake -S (Join-Path $Root "engine") -B $EngineBuild -A x64 "-DLINPHONE_SDK_DIR=$SdkRoot" $DredFlag
if ($LASTEXITCODE -ne 0) { throw "CMake configure failed ($LASTEXITCODE)" }
cmake --build $EngineBuild --config Release
if ($LASTEXITCODE -ne 0) { throw "CMake build failed ($LASTEXITCODE)" }

$EngineDll = Join-Path $EngineBuild "Release\zphone_engine.dll"
if (-not (Test-Path $EngineDll)) {
    throw "Expected $EngineDll not found!"
}
Copy-Item $EngineDll (Join-Path $Root "engine\zphone_engine.dll") -Force

Write-Host "=== Packaging ZPhone.exe with PyInstaller ==="
Push-Location $Root
python -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed ($LASTEXITCODE)" }
python -m pip install -r requirements-windows.txt
if ($LASTEXITCODE -ne 0) { throw "pip install requirements-windows.txt failed ($LASTEXITCODE)" }

python -m PyInstaller `
    --noconfirm `
    --clean `
    --onedir `
    --windowed `
    --name ZPhone `
    --hidden-import PySide6.QtSvg `
    --add-data "assets;assets" `
    --add-data "zphone/portable_update.ps1;zphone" `
    --exclude-module gi `
    --exclude-module gtk `
    run.py
if ($LASTEXITCODE -ne 0) { throw "PyInstaller build failed ($LASTEXITCODE)" }

$AppDist = Join-Path $Root "dist\ZPhone"
Copy-Item $EngineDll $AppDist -Force

# Copy all liblinphone SDK runtime DLLs & plugins
$SdkBin = Join-Path $SdkRoot "bin"
if (Test-Path $SdkBin) {
    Copy-Item (Join-Path $SdkBin "*.dll") $AppDist -Force
}
$SdkLibPlugins = Join-Path $SdkRoot "lib\mediastreamer\plugins"
if (Test-Path $SdkLibPlugins) {
    $DstPlugins = Join-Path $AppDist "lib\mediastreamer\plugins"
    New-Item -ItemType Directory -Force -Path $DstPlugins | Out-Null
    Copy-Item (Join-Path $SdkLibPlugins "*") $DstPlugins -Recurse -Force
}
$SdkShare = Join-Path $SdkRoot "share"
if (Test-Path $SdkShare) {
    Copy-Item $SdkShare $AppDist -Recurse -Force
}

Write-Host "=== Creating Portable ZIP ==="
$ZipOut = Join-Path $Root "dist\ZPhone-$Version-win64-portable.zip"
if (Test-Path $ZipOut) { Remove-Item $ZipOut -Force }
Compress-Archive -Path $AppDist -DestinationPath $ZipOut -Force

Write-Host "=== Creating Windows Installer (Inno Setup) ==="
$Iscc = Get-Command iscc -ErrorAction SilentlyContinue
if (-not $Iscc) {
    $Candidate = "C:\Program Files (x86)\Inno Setup 6\ISCC.exe"
    if (Test-Path $Candidate) { $Iscc = $Candidate }
}
if ($Iscc) {
    & $Iscc "/DMyAppVersion=$Version" (Join-Path $Root "packaging\windows\zphone.iss")
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup (iscc) failed ($LASTEXITCODE)" }
} else {
    Write-Warning "Inno Setup (iscc) not found; skipping Setup.exe creation (portable ZIP is ready)."
}

Pop-Location
Write-Host "=== Done! Artifacts in $Root\dist ==="
Get-ChildItem (Join-Path $Root "dist") | Format-Table Name, Length
