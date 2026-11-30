@echo off
title GexJournal
echo.
echo  ============================================
echo    GexJournal - Trading Journal
echo    http://127.0.0.1:5000
echo  ============================================
echo.

cd /d "%~dp0trading_journal"

REM Servidor en segundo plano y navegador automático
start "GexJournal server" /min cmd /c "python app.py"
timeout /t 2 /nobreak >nul
start "" http://127.0.0.1:5000

echo  Servidor iniciado en segundo plano.
echo  Cierra este script para mantener GexJournal abierto.
pause >nul
