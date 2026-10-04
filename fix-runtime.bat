@echo off
rem Fix venv pyvenv.cfg so both virtualenvs use the bundled Python runtime.
rem Double-click to run ONCE after extracting.
setlocal
chcp 65001 >nul
set "ROOT="
for /d %%D in ("%CD%\*") do set "ROOT=%%~D"
if "%ROOT%"=="" (
  echo ERROR: project folder not found next to this script.
  pause
  exit /b 1
)
set "PYHOME=%ROOT%\.python-runtime"

> "%ROOT%\backend\.venv\pyvenv.cfg" (
  echo home = %PYHOME%
  echo include-system-site-packages = false
  echo version = 3.12.13
)
> "%ROOT%\ai\.venv\pyvenv.cfg" (
  echo home = %PYHOME%
  echo include-system-site-packages = false
  echo version = 3.12.13
)

echo Verifying bundled runtimes:
call "%ROOT%\backend\.venv\Scripts\python.exe" --version
call "%ROOT%\ai\.venv\Scripts\python.exe" --version
echo Done.
pause
