@echo off
setlocal
cd /d "%~dp0..\.."
echo.
echo [Melodify Peer Bridge] Running One-Click Cross-PC & 5-Agent Setup...
echo (If Windows Firewall rules are missing, Windows will ask for a single UAC confirmation.)
echo.
python tools\peer_bridge\network_setup.py --one-click
echo.
if errorlevel 1 (
    echo [WARN] Setup completed with warnings above.
) else (
    echo [OK] Peer Bridge setup and check finished.
)
pause
