@echo off
REM Windows: starts the backend and the Streamlit app. Dashboard: http://localhost:8000/dashboard/
cd /d %~dp0
start "backend" cmd /k uvicorn api:app --host 0.0.0.0 --port 8000
timeout /t 3 >nul
streamlit run streamlit_app.py --server.port 8501
