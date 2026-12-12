@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Family Album
py run.py serve --tunnel
pause
