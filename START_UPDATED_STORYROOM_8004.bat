@echo off
setlocal EnableExtensions
cd /d "%~dp0"
set "STORYROOM_VERIFIED_PORT=8004"
echo ========================================
echo STORYROOM - AUDITED DOCUMENTARY EDITOR (8004)
echo Launch URL: http://127.0.0.1:8004
echo ========================================
echo.
set "STORYROOM_PYTHON=C:\Users\hp\AppData\Local\Programs\Python\Python311\python.exe"
if not exist "%STORYROOM_PYTHON%" set "STORYROOM_PYTHON=.venv\Scripts\python.exe"
if not exist "%STORYROOM_PYTHON%" (
 echo ERROR: Python 3.11 was not found. Install Python 3.11, then try again.
 pause
 exit /b 1
)
set "PYTHONUTF8=1"
set "PYTHONPATH=%CD%\.cache\pylibs;%CD%\.venv\Lib\site-packages"
"%STORYROOM_PYTHON%" verified_launch.py
set "END_CODE=%ERRORLEVEL%"
if not "%END_CODE%"=="0" (
 echo.
 echo Storyroom could not start. Review the error above.
 pause
)
exit /b %END_CODE%
