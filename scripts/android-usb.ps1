# Run from VS Code PowerShell in a checkout with the owner's existing backend data.
[CmdletBinding()]
param([switch]$Rebuild)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root "backend\.venv\Scripts\python.exe"
if (-not $env:ANDROID_HOME) {
    $env:ANDROID_HOME = Join-Path $env:LOCALAPPDATA "Android\Sdk"
}
$env:Path = "$(Join-Path $env:ANDROID_HOME 'platform-tools');$env:Path"
if (-not $env:JAVA_HOME) {
    $studioJava = Join-Path $env:ProgramFiles "Android\Android Studio\jbr"
    if (Test-Path "$studioJava\bin\java.exe") { $env:JAVA_HOME = $studioJava }
}
if (-not (Test-Path $python)) {
    & py.exe -3.11 -m venv (Join-Path $root "backend\.venv")
    if ($LASTEXITCODE -ne 0) { throw "Python 3.11 setup failed." }
}
$requirements = Join-Path $root "backend\requirements.txt"
$stamp = Join-Path $root "backend\.venv\polygen-usb-dependencies"
if ($Rebuild -or !(Test-Path $stamp) -or (Get-Item $requirements).LastWriteTimeUtc -gt (Get-Item $stamp).LastWriteTimeUtc) {
    & $python -m pip install -r $requirements "cryptography>=43,<51"
    if ($LASTEXITCODE -ne 0) { throw "USB dependency setup failed." }
    Set-Content -Path $stamp -Value "ready"
}
$flags = @()
if ($Rebuild) { $flags += "--rebuild" }
& $python (Join-Path $PSScriptRoot "android_usb.py") @flags
if ($LASTEXITCODE -ne 0) { throw "PolyGen USB stopped. Check the preceding message." }
