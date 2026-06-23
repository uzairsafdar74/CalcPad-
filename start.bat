@echo off
title CalcPad AI
echo.
echo  ============================================
echo    CalcPad AI -- Engineering Calculations
echo  ============================================
echo.
echo  Installing dependencies...
pip install -r requirements.txt --quiet
echo.
echo  Starting server...
echo  Open http://localhost:8000 in your browser
echo.
python calcpad_server.py
pause
