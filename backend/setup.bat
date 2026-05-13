@echo off
echo Setting up backend environment...
python -m venv venv
call venv\Scripts\activate.bat
pip install -r requirements.txt
echo Backend setup complete.
pause
