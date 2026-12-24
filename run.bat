@echo off
cd /d "%~dp0"
set PYTHONIOENCODING=utf-8
if not exist data mkdir data
:loop
python bot.py >> data\bot.log 2>&1
timeout /t 5 /nobreak >nul
goto loop
