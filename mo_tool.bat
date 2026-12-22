@echo off
chcp 65001 >nul
cd /d "%~dp0"
python -m ppt2video --gui
if errorlevel 1 (
    echo.
    echo Co loi xay ra! Hay chay cai dat truoc: pip install -e . ^&^& pip install pywin32
    pause
)
