@echo off
echo Starting Cold Email Replier...
start "API Server" cmd /k python api.py
timeout /t 2 /nobreak >nul
start "Streamlit Dashboard" cmd /k streamlit run oneey.py
echo API: http://127.0.0.1:8000/docs
echo Dashboard: http://localhost:8501
