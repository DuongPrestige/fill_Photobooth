@echo off
chcp 65001 > nul
echo ============================================
echo   Photobooth Frame Composer
echo ============================================

set PYTHON=C:\Users\duong\AppData\Local\Python\bin\python.exe

if not exist "%PYTHON%" (
    echo [LOI] Khong tim thay Python tai: %PYTHON%
    echo Vui long cap nhat duong dan trong file run.bat
    pause
    exit /b 1
)

echo Python: %PYTHON%
echo.

echo Kiem tra thu vien...
"%PYTHON%" -c "from PyQt6.QtWidgets import QApplication" >nul 2>&1
if errorlevel 1 (
    echo Cai PyQt6...
    "%PYTHON%" -m pip install PyQt6 --quiet
)
set PYTHONIOENCODING=utf-8

"%PYTHON%" -c "from PIL import Image" >nul 2>&1
if errorlevel 1 (
    echo Cai Pillow...
    "%PYTHON%" -m pip install Pillow --quiet
)

echo Khoi dong ung dung...
echo.
"%PYTHON%" "%~dp0main.py"
if errorlevel 1 (
    echo.
    echo [LOI] Ung dung bi loi.
    pause
)
