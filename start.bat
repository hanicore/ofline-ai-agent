@echo off
cd /d "%~dp0"
set HANI_CHAT_MODEL=llama3.2
set HANI_3D_MODEL=qwen2.5-coder:3b
if not exist .venv ( python -m venv .venv )
.venv\Scripts\python -m pip install -r requirements.txt
start "" http://127.0.0.1:8000
.venv\Scripts\python -m uvicorn server:app --host 127.0.0.1 --port 8000
pause
