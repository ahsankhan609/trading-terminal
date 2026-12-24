#Requires -Version 7.5
# Start the database if needed, then the desktop app with live reload.
$ErrorActionPreference = 'Stop'
$PSNativeCommandUseErrorActionPreference = $true
$root = Split-Path $PSScriptRoot -Parent

docker compose --project-directory $root up -d --wait
pnpm --dir (Join-Path $root 'app') tauri dev
