@echo off
rem LightPhotoLibrary agent setup: double-click this file.
rem It runs install-windows.ps1 even where PowerShell's policy blocks downloaded scripts (a window that
rem opened and closed at once), and keeps this window open so any message can be read.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install-windows.ps1"
if errorlevel 1 (
  echo.
  echo Setup did not finish. The messages above are also in %LOCALAPPDATA%\LightPhotoLibrary\install.log
  pause
)
