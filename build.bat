@echo off
REM migasfree-connect build script for Windows
REM Creates a distributable package

setlocal EnableDelayedExpansion

set "PROJECT_ROOT=%~dp0"

REM Use version from argument, or fall back to pyproject.toml
if not "%~1"=="" (
    set "VERSION=%~1"
    if /i "!VERSION:~0,1!"=="v" set "VERSION=!VERSION:~1!"
    goto version_set
)

for /f "usebackq tokens=*" %%i in (`powershell -NoProfile -Command "(Get-Content pyproject.toml | Select-String '^version').ToString().Split([char]34)[1]"`) do set "VERSION=%%i"

if "%VERSION%"=="" (
    echo ERROR: Could not read version from pyproject.toml
    exit /b 1
)

:version_set

set "WIN_DIR=packaging\windows"
set "DIST_DIR=dist"

echo.
echo ==========================================
echo   Building Migasfree Connect v%VERSION%
echo ==========================================
echo.

REM Create dist directory
if not exist "%DIST_DIR%" mkdir "%DIST_DIR%"

REM Create build directory
set "BUILD_DIR=%DIST_DIR%\migasfree-connect-%VERSION%"
if exist "%BUILD_DIR%" rmdir /s /q "%BUILD_DIR%"
mkdir "%BUILD_DIR%"

echo [1/5] Generating entry point script...
(
    echo #!/usr/bin/python3
    echo from migasfree_connect.cli import main
    echo if __name__ == "__main__":
    echo     main^(^)
) > "%BUILD_DIR%\migasfree-connect"
if %errorlevel% neq 0 (
    echo ERROR: Failed to generate entry point script.
    exit /b 1
)

echo [2/5] Copying source code...
xcopy /E /I /Y "migasfree_connect" "%BUILD_DIR%\migasfree_connect" >nul

echo [3/5] Copying installation scripts...
copy /Y "%WIN_DIR%\install.bat" "%BUILD_DIR%\" >nul
copy /Y "%WIN_DIR%\uninstall.bat" "%BUILD_DIR%\" >nul

echo [4/5] Copying documentation...
copy /Y "README.md" "%BUILD_DIR%\" >nul
copy /Y "LICENSE" "%BUILD_DIR%\" >nul 2>nul

echo [5/5] Creating ZIP package...
REM Check if PowerShell is available for compression
where powershell >nul 2>&1
if %errorlevel% equ 0 (
    set "ZIP_FILE=%DIST_DIR%\migasfree-connect-%VERSION%-windows.zip"
    if exist "!ZIP_FILE!" del "!ZIP_FILE!"
    powershell -Command "Compress-Archive -Path '%BUILD_DIR%\*' -DestinationPath '!ZIP_FILE!'" >nul
    if %errorlevel% equ 0 (
        echo       Created: !ZIP_FILE!
    ) else (
        echo       WARNING: Failed to create ZIP file.
    )
) else (
    echo       PowerShell not found. Skipping ZIP creation.
    echo       Package files are in: %BUILD_DIR%
)

echo.
echo ==========================================
echo   Build Complete!
echo ==========================================
echo.
echo Package contents in: %BUILD_DIR%
dir /b "%BUILD_DIR%"
echo.
