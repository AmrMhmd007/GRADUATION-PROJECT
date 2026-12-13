#!/usr/bin/env bash
# Stop any leftover backend/dashboard from earlier terminals, then start the program fresh.
cd "$(dirname "$0")"
pkill -f "uvicorn app.main" 2>/dev/null || true
pkill -f "vite" 2>/dev/null || true
sleep 1
exec ./start.sh
