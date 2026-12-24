#Requires -Version 7.5
# First-time setup. Safe to run again: it never replaces an existing .env or database.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path $PSScriptRoot -Parent

foreach ($tool in 'docker', 'uv', 'pnpm', 'cargo') {
    if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) {
        throw "$tool was not found. Install it (see README.md), open a new terminal and try again."
    }
}

$envFile = Join-Path $root '.env'
if (-not (Test-Path $envFile)) {
    $password = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
    # Other PostgreSQL servers may already use the usual ports, so take the first free one.
    $used = (Get-NetTCPConnection -State Listen).LocalPort
    $port = 5434..5499 | Where-Object { $_ -notin $used } | Select-Object -First 1
    (Get-Content (Join-Path $root '.env.example') -Raw).Replace('change-me', $password).Replace('5434', $port) |
        Set-Content $envFile -NoNewline
    Write-Host "Created .env with a random database password and port $port."
}

Write-Host 'Starting the database (the first run downloads the image)...'
docker compose --project-directory $root up -d --wait

Write-Host 'Installing backend packages...'
uv sync --project (Join-Path $root 'backend') --locked

Write-Host 'Installing app packages...'
pnpm --dir (Join-Path $root 'app') install --frozen-lockfile

Write-Host 'Setup finished. Start the app with: .\scripts\dev.ps1'
