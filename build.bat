@echo off
chcp 65001 > nul
echo ============================================
echo   Build PhotoboothComposer.exe
echo ============================================

set PYTHON=C:\Users\duong\AppData\Local\Python\bin\python.exe
if not exist "%PYTHON%" (
    echo [LOI] Khong tim thay Python tai: %PYTHON%
    pause
    exit /b 1
)

echo Cai PyInstaller (neu chua co)...
"%PYTHON%" -m pip install pyinstaller --quiet

echo Dang build... (mat 1-3 phut)
"%PYTHON%" -m PyInstaller --noconfirm --onefile --windowed ^
    --name PhotoboothComposer ^
    --distpath "%~dp0dist" --workpath "%~dp0build" ^
    "%~dp0app.py"

if errorlevel 1 (
    echo [LOI] Build that bai.
    pause
    exit /b 1
)

echo Sao chep .exe ra thu muc goc...
copy /Y "%~dp0dist\PhotoboothComposer.exe" "%~dp0PhotoboothComposer.exe" > nul

echo.
echo XONG! File: %~dp0PhotoboothComposer.exe
echo Double-click file do de chay ung dung.
pause
