@echo off
setlocal
cd /d "%~dp0"
title CortesByLRM Studio

echo.
echo ========================================
echo   CortesByLRM Studio - Inicializador
echo ========================================
echo.

where python >nul 2>nul
if errorlevel 1 (
  echo ERRO: Python 3.10+ nao encontrado no PATH.
  echo Instale Python e execute este arquivo novamente.
  pause
  exit /b 1
)

where ffmpeg >nul 2>nul
if errorlevel 1 (
  echo ERRO: FFmpeg nao encontrado no PATH.
  echo Instale FFmpeg e FFprobe no Windows e execute novamente.
  pause
  exit /b 1
)
where ffprobe >nul 2>nul
if errorlevel 1 (
  echo ERRO: FFprobe nao encontrado no PATH.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Criando ambiente virtual gratuito...
  python -m venv .venv
  if errorlevel 1 goto :error
)

call ".venv\Scripts\activate.bat"
echo Verificando dependencias...
python -m pip install -e ".[studio]"
if errorlevel 1 goto :error

echo.
echo Abrindo navegador em http://127.0.0.1:8788
echo Arquivos privados ficam no computador local.
echo Para encerrar pressione Ctrl+C neste terminal.
echo.
start "" "http://127.0.0.1:8788"
python -m cortesbylrm.studio
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Falha na inicializacao. Confira as mensagens acima.
pause
exit /b 1
