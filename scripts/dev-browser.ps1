#Requires -Version 7.5
# Run the backend and UI without the desktop window, at http://localhost:1420.
$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent

$env:MT_API_PORT = '8765'
$env:MT_API_TOKEN = [Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(24))
$env:VITE_API_URL = "http://127.0.0.1:$env:MT_API_PORT"
$env:VITE_API_TOKEN = $env:MT_API_TOKEN
$env:MT_PARENT_WATCH = '1'

$start = [Diagnostics.ProcessStartInfo]::new((Join-Path $root 'backend\.venv\Scripts\python.exe'))
$start.ArgumentList.Add('-m')
$start.ArgumentList.Add('macro_terminal')
$start.WorkingDirectory = Join-Path $root 'backend'
# The backend exits when this pipe closes, which happens however this script ends.
$start.RedirectStandardInput = $true
$backend = [Diagnostics.Process]::Start($start)

try { pnpm --dir (Join-Path $root 'app') dev }
finally { $backend.StandardInput.Close() }
