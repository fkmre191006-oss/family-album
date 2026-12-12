@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Installing Family Album...
py -m pip install -r requirements.txt
where cloudflared >nul 2>nul || winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements
py run.py doctor
echo.
echo Done. Next: docs\google-setup.md, then double-click start.bat
pause
