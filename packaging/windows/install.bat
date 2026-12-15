@echo off
REM migasfree-connect installer for Windows
REM Run this script as Administrator

setlocal EnableDelayedExpansion

set "INSTALL_DIR=%ProgramFiles%\migasfree-connect"
set "SCRIPT_NAME=migasfree-connect"
set "SILENT=0"
if /i "%~1"=="/S" set "SILENT=1"
if /i "%~1"=="--silent" set "SILENT=1"

echo.
echo ==========================================
echo   Migasfree Connect Installer for Windows
echo ==========================================
echo.

REM Check for Administrator privileges
net session >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: This script requires Administrator privileges.
    echo Right-click and select "Run as administrator".
    if "%SILENT%"=="0" pause
    exit /b 1
)

REM Check Python installation
python --version >nul 2>&1
if %errorlevel% neq 0 (
    echo ERROR: Python is not installed or not in PATH.
    echo Please install Python 3.8+ from https://www.python.org/downloads/
    if "%SILENT%"=="0" pause
    exit /b 1
)

echo [1/4] Checking Python version...
for /f "tokens=2" %%i in ('python --version 2^>^&1') do set PYTHON_VERSION=%%i
echo       Python %PYTHON_VERSION% found.

echo.
echo [2/4] Installing Python dependencies...
pip install --upgrade cryptography requests websockets urllib3
if %errorlevel% neq 0 (
    echo ERROR: Failed to install dependencies.
    if "%SILENT%"=="0" pause
    exit /b 1
)

echo.
echo [3/4] Creating installation directory...
if not exist "%INSTALL_DIR%" mkdir "%INSTALL_DIR%"

echo.
echo [4/4] Copying connect script and package...
copy /Y "%~dp0%SCRIPT_NAME%" "%INSTALL_DIR%\%SCRIPT_NAME%.py" >nul
if %errorlevel% neq 0 (
    echo ERROR: Failed to copy script.
    if "%SILENT%"=="0" pause
    exit /b 1
)

if not exist "%~dp0migasfree_connect" (
    echo ERROR: migasfree_connect package directory not found alongside installer.
    if "%SILENT%"=="0" pause
    exit /b 1
)
if exist "%INSTALL_DIR%\migasfree_connect" rmdir /s /q "%INSTALL_DIR%\migasfree_connect"
xcopy /E /I /Y "%~dp0migasfree_connect" "%INSTALL_DIR%\migasfree_connect" >nul
if %errorlevel% neq 0 (
    echo ERROR: Failed to copy migasfree_connect package.
    if "%SILENT%"=="0" pause
    exit /b 1
)

REM Create batch wrapper for easy execution
(
    echo @echo off
    echo python "%%~dp0%SCRIPT_NAME%.py" %%*
) > "%INSTALL_DIR%\%SCRIPT_NAME%.bat"

REM Add to Machine PATH idempotently while preserving REG_EXPAND_SZ
echo.
echo Adding to PATH...
powershell -NoProfile -Command "$dir = '%INSTALL_DIR%'; $key = [Microsoft.Win32.Registry]::LocalMachine.OpenSubKey('SYSTEM\CurrentControlSet\Control\Session Manager\Environment', $true); $p = $key.GetValue('Path', '', [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames); $parts = @(); if ($p) { $parts = $p.Split(';') | Where-Object { $_ -and $_.TrimEnd('\') -ne $dir.TrimEnd('\') } }; $parts += $dir; $key.SetValue('Path', ($parts -join ';'), [Microsoft.Win32.RegistryValueKind]::ExpandString); $key.Close()" >nul 2>&1
if %errorlevel% equ 0 (
    echo       Added %INSTALL_DIR% to system PATH.
) else (
    echo       WARNING: Could not add to PATH. You may need to add manually.
)

echo.
echo ==========================================
echo   Installation Complete!
echo ==========================================
echo.
echo Installation directory: %INSTALL_DIR%
echo.
echo Usage:
echo   migasfree-connect -t ssh -a CID-123 -m https://your-server root
echo.
echo NOTE: You may need to restart your terminal for PATH changes to take effect.
echo.
if "%SILENT%"=="0" pause
