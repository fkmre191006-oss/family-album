@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Family Album (open to any phone)
py run.py serve --tailscale --public
pause
