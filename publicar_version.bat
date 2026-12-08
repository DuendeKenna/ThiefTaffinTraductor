@echo off
chcp 65001 > nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

set "PY=backend\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

set /p CUR_VER=<VERSION
echo ============================================================
echo   ThiefTaffinTraductor (TTT) — Publicar nueva version
echo ============================================================
echo   Version actual: v%CUR_VER%
echo.
echo   Elegi el tipo de version (Enter = alpha):
echo     [1] alpha   (ej. 0.1.0-alpha.1 -^> 0.1.0-alpha.2)
echo     [2] beta    (ej. 0.1.0-beta.1)
echo     [3] patch   (ej. 0.1.0 / 0.1.1)
echo     [4] minor   (ej. 0.2.0)
echo     [0] Cancelar
echo.
set "OPT=1"
set /p "OPT=Opcion [1]: "

set "KIND="
if "%OPT%"=="1" set "KIND=alpha"
if "%OPT%"=="2" set "KIND=beta"
if "%OPT%"=="3" set "KIND=patch"
if "%OPT%"=="4" set "KIND=minor"
if "%OPT%"=="0" goto :cancel
if "%KIND%"=="" (
    echo Opcion invalida.
    pause
    exit /b 1
)

echo.
echo --- Vista previa ---
"%PY%" scripts\bump_version.py --dry-run %KIND%
if errorlevel 1 (
    echo.
    echo [ERROR] No se pudo calcular la siguiente version.
    pause
    exit /b 1
)

echo.
set "CONFIRM=S"
set /p "CONFIRM=Confirmar commit, tag y push a GitHub? [S/N] (Enter=S): "
if /i not "%CONFIRM%"=="S" goto :cancel

echo.
echo --- Actualizando VERSION, README.md, CHANGELOG.md y creando tag ---
"%PY%" scripts\bump_version.py %KIND%
if errorlevel 1 (
    echo.
    echo [ERROR] Fallo bump_version.py. Revisa si tenes cambios sin commitear o errores de git.
    pause
    exit /b 1
)

echo.
echo --- Subiendo commits y tag a GitHub (dispara GitHub Actions Release) ---
git push origin main --tags
if errorlevel 1 (
    echo.
    echo [ERROR] Fallo git push. Revisa tu conexion o permisos de git.
    pause
    exit /b 1
)

set /p NEW_VER=<VERSION
echo.
echo ============================================================
echo   ¡Listo! Version v%NEW_VER% publicada en GitHub.
echo   GitHub Actions compilara y subira TTT.exe automaticamente:
echo   https://github.com/DuendeKenna/ThiefTaffinTraductor/releases
echo ============================================================
echo.
pause
exit /b 0

:cancel
echo.
echo Operacion cancelada.
pause
exit /b 0
