@echo off
chcp 65001 > nul
setlocal
echo ============================================
echo   Build PhotoboothComposer.exe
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

echo Sao chep .exe ra thu muc goc...
copy /Y "%~dp0dist\PhotoboothComposer.exe" "%~dp0PhotoboothComposer.exe" > nul

echo.
echo XONG! File: %~dp0PhotoboothComposer.exe
echo LUU Y: khi chay, dat file .exe CUNG THU MUC voi 'frames\' (va 'frames_meta.json').
echo        Thu muc 'output\' se tu tao khi xuat anh.
pause
