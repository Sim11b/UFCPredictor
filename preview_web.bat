@echo off
rem Refreshes the data on this PC and opens the app at http://localhost:8700
cd /d "%~dp0"
python -m pip install -q -r requirements.txt
python scrape.py
start "" http://localhost:8700
python -m http.server 8700 --directory web
