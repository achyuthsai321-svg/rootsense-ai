@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" py -3.12 -m venv .venv
if not exist ".venv\Scripts\python.exe" goto fail
.venv\Scripts\python.exe -m pip install -r requirements.txt || goto fail
echo Open http://127.0.0.1:8011 after the server starts.
.venv\Scripts\python.exe app.py
pause
exit /b
:fail
echo Check Python 3.12, the Windows Python launcher and your Internet connection.
pause
exit /b 1
