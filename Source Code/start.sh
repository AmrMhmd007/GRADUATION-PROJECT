#!/bin/bash
# Starts backend (port 8000) + dashboard (port 5173) together. Ctrl+C stops both.  Usage:  ./start.sh
cd "$(dirname "$0")"
ROOT="$PWD"
[ -d backend/.venv ] || { echo "First run ./setup.sh"; exit 1; }

# free the ports if an old run is still alive
for P in 8000 5173; do PID=$(lsof -ti tcp:$P 2>/dev/null || true); [ -n "$PID" ] && kill $PID 2>/dev/null; done
sleep 1

IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<your-mac-ip>")
echo "----------------------------------------------"
echo " Laptop : http://localhost:5173"
echo " Phone  : http://$IP:5173   (same Wi-Fi)"
echo "----------------------------------------------"

( cd "$ROOT/backend" && source .venv/bin/activate && exec uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 ) &
BACK=$!
( cd "$ROOT/dashboard" && exec npm run dev ) &
FRONT=$!
trap 'kill $BACK $FRONT 2>/dev/null; exit 0' INT TERM
wait
