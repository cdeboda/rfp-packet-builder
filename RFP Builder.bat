@echo off
rem Starts RFP Builder. Your browser opens on the form once it's ready. Close this window (or use Quit) to stop it.
title RFP Builder
cd /d "%~dp0"
set PYTHONHOME=
set PYTHONPATH=
set PYTHONNOUSERSITE=1
if exist "update-unfinished.txt" goto unfinished
:start
echo Starting RFP Builder. Your browser opens as soon as it's ready.
echo Keep this window open while you work. Close it, or click Quit in the builder, to stop it.
start "" "python\pythonw.exe" "app\open_browser.py" http://localhost:8501
rem One line, because an update can replace this file while the app runs, and Windows reads it line by line.
("python\python.exe" -X utf8 "app\run.py" || pause) & exit /b

:unfinished
rem An update was cut off, as by a power loss. The files of the version before it are in a temporary folder.
set "WORK="
set /p WORK=<"update-unfinished.txt"
if not defined WORK goto lost
set "WORK=%TEMP%\%WORK%"
del "%WORK%\busy" >nul 2>&1
if exist "%WORK%\busy" goto busy
if not exist "%WORK%\old\app\app.py" goto lost
echo The last update was cut off. Putting back the version you had.
"%SystemRoot%\System32\robocopy.exe" "%WORK%\old\app" "app" /MIR /IS /IT /R:10 /W:1 >nul
if errorlevel 8 goto stuck
if not exist "%WORK%\old\python\python.exe" goto beside
"%SystemRoot%\System32\robocopy.exe" "%WORK%\old\python" "python" /MIR /IS /IT /R:10 /W:1 >nul
if errorlevel 8 goto stuck
:beside
for %%F in (README.md CHANGELOG.md) do if exist "%WORK%\old\%%F" copy /y "%WORK%\old\%%F" "%%F" >nul
echo Done. Your data wasn't changed.
rem One line again, because it replaces this file. The last part starts the launcher that was put back.
(if exist "%WORK%\old\RFP Builder.bat" copy /y "%WORK%\old\RFP Builder.bat" "RFP Builder.bat" >nul) & del "update-unfinished.txt" & echo done>"%WORK%\done" & "%~f0"

:lost
del "update-unfinished.txt"
echo The last update was cut off, and the files of the version you had are gone.
echo If RFP Builder doesn't start now, unzip the newest full zip into this folder.
echo Your data wasn't changed.
echo.
pause
goto start

:busy
echo An update is being installed in another window. Wait until it's finished.
echo.
pause
exit /b 1

:stuck
echo The version you had couldn't be put back, because a file is in use.
echo Close other programs that use this folder, then start RFP Builder again.
echo.
pause
exit /b 1
