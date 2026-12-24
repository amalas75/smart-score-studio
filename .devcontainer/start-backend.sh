#!/usr/bin/env bash
pkill -f "uvicorn main:app" || true
cd /workspaces/smart-score-studio/backend
nohup python3 -m uvicorn main:app --host 0.0.0.0 --port 8000 > /tmp/uvicorn.log 2>&1 &
