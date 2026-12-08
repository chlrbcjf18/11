@echo off
rem Double-click: downloads the latest bot, then runs it on this PC with the live screen at http://localhost:8080
setlocal
cd /d "%USERPROFILE%\Downloads"

python -c "print(1)" >nul 2>nul
if errorlevel 1 goto install_python

echo Downloading the latest version...
powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference='SilentlyContinue'; Invoke-WebRequest 'https://github.com/chlrbcjf18/11/archive/refs/heads/ccr-e15dae99-2t8pjq.zip' -OutFile memebot.zip; Expand-Archive memebot.zip -DestinationPath . -Force"
if errorlevel 1 goto download_failed

cd /d "%USERPROFILE%\Downloads\11-ccr-e15dae99-2t8pjq"
call run_windows.bat
exit /b

:install_python
echo Python is not installed. Installing it now...
winget install -e --id Python.Python.3.12 --accept-package-agreements --accept-source-agreements
echo.
echo Python install finished. Close this window and double-click this file again.
pause
exit /b

:download_failed
echo Download failed. Check the internet connection and try again.
pause
exit /b
