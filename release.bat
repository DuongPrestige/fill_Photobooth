@echo off
chcp 65001 > nul
REM Dong goi + phat hanh len GitHub Releases (xem release.py). Truoc do: tang APP_VERSION trong constants.py.
set PYTHONIOENCODING=utf-8
py -3 "%~dp0release.py" %*
if errorlevel 1 (
    echo [LOI] Phat hanh that bai.
)
pause
