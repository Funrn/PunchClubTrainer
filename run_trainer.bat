@echo off
setlocal
cd /d "%~dp0"

if exist "%~dp0release\PunchClubTrainer.exe" (
  start "" "%~dp0release\PunchClubTrainer.exe"
  exit /b
)
if exist "%~dp0PunchClubTrainer.exe" (
  start "" "%~dp0PunchClubTrainer.exe"
  exit /b
)

where py >nul 2>nul
if not errorlevel 1 (
  start "" py -3w "%~dp0punch_club_trainer.py"
  exit /b
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw "%~dp0punch_club_trainer.py"
  exit /b
)
where python >nul 2>nul
if not errorlevel 1 (
  python "%~dp0punch_club_trainer.py"
  exit /b
)

echo Python 3 was not found.
echo Install Python 3.9+ from https://www.python.org/downloads/ then run:
echo     pip install numpy
echo and start this file again.
pause