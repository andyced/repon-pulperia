@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "PY="
where py >nul 2>&1
if %errorlevel%==0 (
  py -3 -c "import sys" >nul 2>&1
  if %errorlevel%==0 set "PY=py -3"
)
if not defined PY (
  where python >nul 2>&1
  if %errorlevel%==0 set "PY=python"
)
if not defined PY (
  echo Instala Python 3.10 o superior y vuelve a abrir este archivo.
  echo https://www.python.org/downloads/
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno local .venv ...
  %PY% -m venv .venv
  if errorlevel 1 (
    echo No se pudo crear el entorno.
    pause
    exit /b 1
  )
)

echo Instalando dependencias ...
".venv\Scripts\python.exe" -m pip install -r requirements.txt -q
if errorlevel 1 (
  echo Fallo pip. Revisa la conexion e intenta otra vez.
  pause
  exit /b 1
)

echo Abriendo Repon ...
".venv\Scripts\python.exe" -m streamlit run "app.py"
if errorlevel 1 pause
