@echo off
rem Starts RFP Builder. Your browser opens on the form. Close this window to stop it.
title RFP Builder
cd /d "%~dp0app"
set PYTHONHOME=
set PYTHONPATH=
set PYTHONNOUSERSITE=1
echo Starting RFP Builder. Your browser will open in a few seconds.
echo Keep this window open while you work. Close it to stop the builder.
"%~dp0python\python.exe" -m streamlit run app.py
if errorlevel 1 pause
