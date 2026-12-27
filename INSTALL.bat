@echo off
setlocal
cd /d "%~dp0"
echo Bakuga Content Factory - installation
where py >nul 2>&1
if errorlevel 1 goto python_missing
py -3.11 -c "import tkinter; import struct; assert struct.calcsize('P') == 8" >nul 2>&1
if errorlevel 1 goto python_missing
where ffmpeg >nul 2>&1
if errorlevel 1 goto ffmpeg_missing
where ffprobe >nul 2>&1
if errorlevel 1 goto ffmpeg_missing
where ffplay >nul 2>&1
if errorlevel 1 goto ffmpeg_missing
if not exist ".venv\Scripts\python.exe" (
  py -3.11 -m venv .venv
  if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -c "from faster_whisper import WhisperModel; import tkinter"
if errorlevel 1 goto failed
echo Installation complete. Run START.bat.
pause
exit /b 0
:python_missing
echo Install Python 3.11 x64 with Tcl/Tk and Python launcher:
echo https://www.python.org/downloads/windows/
echo Or run: winget install -e --id Python.Python.3.11
echo Open a NEW terminal and run INSTALL.bat again.
pause
exit /b 1
:ffmpeg_missing
echo Install a full FFmpeg build including ffplay, ffprobe and libass:
echo winget install -e --id Gyan.FFmpeg
echo https://ffmpeg.org/download.html
echo Open a NEW terminal and run INSTALL.bat again.
pause
exit /b 1
:failed
echo Installation failed. Copy the error above and see README_RU.md.
pause
exit /b 1
