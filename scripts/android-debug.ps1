# Build the standard debug APK without requiring a connected phone.
$ErrorActionPreference = 'Stop'
Push-Location "$PSScriptRoot/../frontend"
try {
    if ($env:VITE_POLYGEN_USB -eq '1') { throw 'Use android-usb.ps1 for USB mode.' }
    npm.cmd run build
    if ($LASTEXITCODE) { throw 'Web build failed' }
    npx.cmd --no-install cap sync android
    if ($LASTEXITCODE) { throw 'Capacitor sync failed' }
    Set-Location android
    .\gradlew.bat assembleDebug
    if ($LASTEXITCODE) { throw 'Android build failed' }
    Get-Item app/build/outputs/apk/debug/app-debug.apk
} finally {
    Pop-Location
}
