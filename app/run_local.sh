#!/usr/bin/env bash
# Starts the backend (port 8000) and the Streamlit app (port 8501).
# Dashboard: http://localhost:8000/dashboard/   App: http://localhost:8501
# Try without any models first:  APP_FAKE=1 ./run_local.sh
set -e
cd "$(dirname "$0")"
uvicorn api:app --host 0.0.0.0 --port 8000 &
API_PID=$!
trap 'kill $API_PID' EXIT
sleep 3
streamlit run streamlit_app.py --server.port 8501
