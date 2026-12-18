@echo off
setlocal
cd /d "%~dp0"
if not exist "%~dp0build" mkdir "%~dp0build"
echo This will build release\PunchClubTrainer.exe with PyInstaller.
python -m pip install pyinstaller numpy
python -m PyInstaller --noconfirm --onefile --noconsole --clean --name PunchClubTrainer --distpath "%~dp0release" --workpath "%~dp0build" --specpath "%~dp0build" "%~dp0punch_club_trainer.py"
pause