@echo off
setlocal
cd /d "%~dp0" || exit /b 1
if not exist "dist\windows\Waimai.exe" (
    python -ISB -X utf8 "windows\build.py"
    if errorlevel 1 (
        echo Build failed. Check Python 3.11+, pip and .NET 10 SDK.
        pause
        exit /b 1
    )
)
start "" "%~dp0dist\windows\Waimai.exe"
