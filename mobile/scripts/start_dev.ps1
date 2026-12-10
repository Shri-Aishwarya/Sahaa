<#
.SYNOPSIS
  Start the Sahaa Expo dev server for the web browser and for Expo Go on a phone.

.DESCRIPTION
  One server serves both. The app finds the backend by itself:
  - in the browser: http://localhost:<ApiPort>
  - in Expo Go: the same computer that served the app, at port <ApiPort>
  Start the backend first (backend\scripts\run_dev.ps1, with -Lan for a phone).
  Port 8081 is left alone because other projects use it.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File mobile\scripts\start_dev.ps1
  Then press "w" for the browser, or scan the QR code with Expo Go.
#>
param(
    [int]$Port = 8090,
    [int]$ApiPort = 8001,
    [string]$DevUserId = 'demo_user'
)

$ErrorActionPreference = 'Stop'
$mobileDir = Split-Path -Parent $PSScriptRoot
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Stop the other Expo server or pass -Port <number>."
}

# An explicit EXPO_PUBLIC_API_BASE_URL would override the automatic address
# (and "localhost" does not work from a phone), so it is cleared here.
$saved = @{
    EXPO_PUBLIC_API_BASE_URL = $env:EXPO_PUBLIC_API_BASE_URL
    EXPO_PUBLIC_API_PORT     = $env:EXPO_PUBLIC_API_PORT
    EXPO_PUBLIC_DEV_USER_ID  = $env:EXPO_PUBLIC_DEV_USER_ID
}
Remove-Item Env:EXPO_PUBLIC_API_BASE_URL -ErrorAction SilentlyContinue
$env:EXPO_PUBLIC_API_PORT = "$ApiPort"
$env:EXPO_PUBLIC_DEV_USER_ID = $DevUserId

Push-Location $mobileDir
try {
    npx expo start --port $Port --lan --clear
}
finally {
    Pop-Location
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
