@echo off
rem One-time setup of RFP Builder from a copy of the repo on Windows:
rem builds python\ (Python + libraries) next to app\ and makes the data\ folder.
rem Needs internet. Not needed for a normal install from the full zip.
setlocal
cd /d "%~dp0"
if exist "python\python.exe" (
  echo python\ is already set up.
) else (
  echo Downloading Python...
  powershell -NoProfile -ExecutionPolicy Bypass -Command ^
    "$v=(Get-Content 'build\python-version.txt').Trim();" ^
    "$u='https://api.nuget.org/v3-flatcontainer/python/'+$v+'/python.'+$v+'.nupkg';" ^
    "Invoke-WebRequest $u -OutFile \"$env:TEMP\rfpbuilder-python.zip\";" ^
    "Expand-Archive \"$env:TEMP\rfpbuilder-python.zip\" \"$env:TEMP\rfpbuilder-python\" -Force;" ^
    "Move-Item \"$env:TEMP\rfpbuilder-python\tools\" 'python';" ^
    "Remove-Item \"$env:TEMP\rfpbuilder-python*\" -Recurse -Force"
  if not exist "python\python.exe" (
    echo Python download failed.
    pause
    exit /b 1
  )
  echo Installing libraries...
  "python\python.exe" -m ensurepip --upgrade
  "python\python.exe" -m pip install --no-warn-script-location -r build\requirements.txt -c build\constraints.txt
  if errorlevel 1 (
    echo Library install failed.
    pause
    exit /b 1
  )
)
if not exist "data" mkdir data
echo Setup done. Start the builder with "RFP Builder.bat".
pause
