<#
.SYNOPSIS
  Run the Sahaa development backend with persistent storage in backend/data/sahaa_dev.db.

.DESCRIPTION
  - Profiles, conversations and memories are kept in backend/data/sahaa_dev.db
    (git-ignored). The original backend/data/sahaa.db is never opened.
  - Conversations are enabled. The AI provider comes from backend/.env
    (default: "stub", labelled placeholder replies, not AI).
  - Run it in your own terminal so it keeps running until you press Ctrl+C.

.PARAMETER SimulatedMemories
  Development only, stub provider only: ending a conversation creates one
  TEST suggestion (labelled "TEST DATA, not AI-generated") copied from a
  sentence you typed, so the memory review flow can be tried without a key.

.PARAMETER Lan
  Listen on all network interfaces so a phone on the same Wi-Fi can connect
  (Expo Go). Development sign-in is NOT secure: anyone on the network could
  read or change data. Use only on a trusted home network.

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File backend\scripts\run_dev.ps1 -SimulatedMemories
#>
param(
    [int]$Port = 8001,
    [switch]$SimulatedMemories,
    [switch]$Lan,
    [string[]]$WebOrigins = @('http://localhost:8090', 'http://127.0.0.1:8090')
)

$ErrorActionPreference = 'Stop'
$backendDir = Split-Path -Parent $PSScriptRoot
$python = Join-Path $backendDir '.venv\Scripts\python.exe'
$devDb = Join-Path $backendDir 'data\sahaa_dev.db'

if (-not (Test-Path $python)) { throw "Python virtual environment not found: $python" }
if (Get-NetTCPConnection -State Listen -LocalPort $Port -ErrorAction SilentlyContinue) {
    throw "Port $Port is already in use. Stop the other server or pass -Port <number>."
}

$vars = @{
    SAHAA_ENVIRONMENT                  = 'development'
    SAHAA_STORAGE_BACKEND              = 'sqlite'
    SAHAA_DATABASE_URL                 = 'sqlite:///' + ($devDb -replace '\\', '/')
    SAHAA_CONVERSATION_STORAGE_ENABLED = 'true'
    SAHAA_CORS_ALLOWED_ORIGINS         = (ConvertTo-Json -Compress @($WebOrigins))
    PYTHONDONTWRITEBYTECODE            = '1'
}
if ($SimulatedMemories) {
    $vars['SAHAA_DEV_SIMULATED_MEMORIES'] = 'true'
    $vars['SAHAA_AI_PROVIDER'] = 'stub'
}

$saved = @{}
foreach ($name in $vars.Keys) {
    $saved[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    [Environment]::SetEnvironmentVariable($name, $vars[$name], 'Process')
}

$bindHost = if ($Lan) { '0.0.0.0' } else { '127.0.0.1' }
Write-Host "Sahaa dev backend  : http://127.0.0.1:$Port  (health: /api/v1/health)"
Write-Host "Database           : $devDb"
Write-Host ("Test suggestions   : " + $(if ($SimulatedMemories) { 'ON (stub only, labelled TEST DATA)' } else { 'off' }))
if ($Lan) {
    $ips = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object { $_.IPAddress -notlike '127.*' -and $_.IPAddress -notlike '169.254.*' -and $_.PrefixOrigin -ne 'WellKnown' } |
        Select-Object -ExpandProperty IPAddress
    Write-Host "Phone access (LAN) : $(( $ips | ForEach-Object { "http://${_}:$Port" }) -join ', ')"
    Write-Warning 'Development sign-in is not secure. Use only on a trusted home Wi-Fi network.'
}
Write-Host 'Press Ctrl+C to stop.'

Push-Location $backendDir  # so backend/.env is read
try {
    & $python -B -m uvicorn main:app --host $bindHost --port $Port
}
finally {
    Pop-Location
    foreach ($name in $saved.Keys) {
        [Environment]::SetEnvironmentVariable($name, $saved[$name], 'Process')
    }
}
