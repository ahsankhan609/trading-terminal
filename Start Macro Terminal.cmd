@echo off
rem Starts Macro Terminal. The first time, it also sets it up. See README.md.
rem The window has to stay open: it connects the app in Docker to MetaTrader 5.
title Macro Terminal - keep this window open (you can minimise it)
cd /d "%~dp0backend"
where uv >nul 2>nul
if errorlevel 1 (
  echo uv is not installed yet. See the README, "Set it up on a computer".
  pause
  exit /b 1
)
rem 75 means that a new version was installed and wants to start.
for /l %%i in (0,0,1) do (
  uv run --frozen --no-dev python -m macro_terminal.helper
  if not errorlevel 75 (
    pause
    exit /b 1
  )
)
