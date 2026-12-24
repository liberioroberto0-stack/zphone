param(
    [Parameter(Mandatory = $true)][string]$Stage,
    [Parameter(Mandatory = $true)][string]$AppExe,
    [Parameter(Mandatory = $true)][int]$AppPid,
    [Parameter(Mandatory = $true)][string]$Archive
)

$ErrorActionPreference = 'Stop'
$appDir = Split-Path -Parent $AppExe
$newFiles = Join-Path $Stage 'extracted\ZPhone'
$backupDir = Join-Path $Stage 'backup'
$log = Join-Path $Stage 'update-error.log'
$changes = [System.Collections.Generic.List[object]]::new()
$appExited = $false

try {
    $app = Get-Process -Id $AppPid -ErrorAction SilentlyContinue
    if ($app -and -not $app.WaitForExit(30000)) {
        throw 'ZPhone did not exit within 30 seconds.'
    }
    $appExited = $true

    foreach ($file in Get-ChildItem -LiteralPath $newFiles -File -Recurse -Force) {
        $relative = $file.FullName.Substring($newFiles.Length + 1)
        $destination = Join-Path $appDir $relative
        $parent = Split-Path -Parent $destination
        # A junction or link in the installation must not redirect an update outside it.
        for ($path = $destination; $path -ne $appDir; $path = Split-Path -Parent $path) {
            $item = Get-Item -LiteralPath $path -Force -ErrorAction SilentlyContinue
            if ($item -and ($item.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw "Cannot update a linked path: $path"
            }
        }
        if ([IO.Directory]::Exists($destination)) {
            throw "A directory occupies the destination: $destination"
        }
        [IO.Directory]::CreateDirectory($parent) | Out-Null
        $backup = $null
        if ([IO.File]::Exists($destination)) {
            $backup = Join-Path $backupDir $relative
            [IO.Directory]::CreateDirectory((Split-Path -Parent $backup)) | Out-Null
            [IO.File]::Replace($file.FullName, $destination, $backup)
        } else {
            [IO.File]::Move($file.FullName, $destination)
        }
        $changes.Add(@{ Destination = $destination; Backup = $backup })
    }
    Start-Process -FilePath $AppExe -WorkingDirectory $appDir
} catch {
    $failure = $_
    $rollbackErrors = @()
    for ($index = $changes.Count - 1; $index -ge 0; $index--) {
        $change = $changes[$index]
        try {
            if ($change.Backup) {
                $failedFile = Join-Path $Stage ([Guid]::NewGuid().ToString('N'))
                [IO.File]::Replace($change.Backup, $change.Destination, $failedFile)
            } else {
                [IO.File]::Delete($change.Destination)
            }
        } catch {
            $rollbackErrors += $_
        }
    }
    @($failure) + $rollbackErrors | Out-File -LiteralPath $log -Encoding utf8
    if ($appExited -and $rollbackErrors.Count -eq 0) {
        Start-Process -FilePath $AppExe -WorkingDirectory $appDir -ErrorAction SilentlyContinue
    }
    if ([Environment]::OSVersion.Platform -eq [PlatformID]::Win32NT) {
        Add-Type -AssemblyName System.Windows.Forms
        [System.Windows.Forms.MessageBox]::Show("ZPhone update failed. Details: $log", 'ZPhone') | Out-Null
    }
    exit 1
}

Remove-Item -LiteralPath $Archive -Force -ErrorAction SilentlyContinue
Remove-Item -LiteralPath $Stage -Recurse -Force -ErrorAction SilentlyContinue
