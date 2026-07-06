@echo off
chcp 65001 > nul
setlocal EnableDelayedExpansion
echo ============================================
echo   Build PhotoboothComposer versioned .exe
echo ============================================

REM --- Tim Python (py launcher hoac python trong PATH) ---
set "PY="
py -3 --version >nul 2>&1 && set "PY=py -3"
if not defined PY (
    python --version >nul 2>&1 && set "PY=python"
)
if not defined PY (
    echo [LOI] Khong tim thay Python 3. Hay cai Python va them vao PATH.
    pause
    exit /b 1
)
echo Dung Python: %PY%

echo Cai PyInstaller (neu chua co)...
%PY% -m pip install pyinstaller --quiet

echo Dang build... (mat 1-3 phut)
%PY% -m PyInstaller --noconfirm --onefile --windowed ^
    --name PhotoboothComposer ^
    --distpath "%~dp0dist" --workpath "%~dp0build" --specpath "%~dp0build" ^
    "%~dp0main.py"

if errorlevel 1 (
    echo [LOI] Build that bai.
    pause
    exit /b 1
)

echo Tim version tiep theo...
set "NEXT_MINOR=1"
for /f "delims=" %%F in ('dir /b "%~dp0PhotoboothComposer_v1.*.exe" 2^>nul') do (
    set "FN=%%~nF"
    set "VER=!FN:PhotoboothComposer_v1.=!"
    set /a N=!VER!+1 2>nul
    if !N! GTR !NEXT_MINOR! set "NEXT_MINOR=!N!"
)
set "OUT_EXE=%~dp0PhotoboothComposer_v1.%NEXT_MINOR%.exe"

echo Sao chep .exe version moi ra thu muc goc...
copy /Y "%~dp0dist\PhotoboothComposer.exe" "%OUT_EXE%" > nul

echo.
echo XONG. File: %OUT_EXE%
echo LUU Y: khi chay, dat file .exe CUNG THU MUC voi 'frames\' (va 'frames_meta.json').
echo        Thu muc 'output\' se tu tao khi xuat anh.
pause
