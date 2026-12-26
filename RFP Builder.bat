@echo off
rem Starts RFP Builder. Your browser opens on the form once it's ready. Close this window (or use Quit) to stop it.
title RFP Builder
cd /d "%~dp0app"
set PYTHONHOME=
set PYTHONPATH=
set PYTHONNOUSERSITE=1
echo Starting RFP Builder. Your browser opens as soon as it's ready.
echo Keep this window open while you work. Close it, or click Quit in the builder, to stop it.
start "" "%~dp0python\pythonw.exe" "%~dp0app\open_browser.py" http://localhost:8501
"%~dp0python\python.exe" -m streamlit run app.py
if errorlevel 1 pause
