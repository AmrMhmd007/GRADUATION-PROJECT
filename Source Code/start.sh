#!/bin/bash
# Starts EVERYTHING together: backend (8000) + dashboard (5173) + Cloudflare https tunnel (for the phone camera / Face ID).
# Ctrl+C stops all.   Usage:  ./start.sh          (with tunnel, if cloudflared is installed)
#                             ./start.sh --no-tunnel
cd "$(dirname "$0")"
ROOT="$PWD"
# first run (or new packages after an update): install automatically, nothing to remember
if [ ! -d backend/.venv ] || [ ! -d dashboard/node_modules ]; then ./setup.sh || exit 1; fi
( cd backend && source .venv/bin/activate && pip install -q -r requirements.txt ) >/dev/null 2>&1
# the https tunnel for the phone camera: install it once if Homebrew is there
if [ "$1" != "--no-tunnel" ] && ! command -v cloudflared >/dev/null 2>&1 && command -v brew >/dev/null 2>&1; then
  echo "Installing cloudflared (one time)..."; brew install cloudflared >/dev/null 2>&1 || true
fi

for P in 8000 5173; do PID=$(lsof -ti tcp:$P 2>/dev/null || true); [ -n "$PID" ] && kill $PID 2>/dev/null; done
pkill -f "cloudflared tunnel --url" 2>/dev/null
sleep 1

IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<your-mac-ip>")

( cd "$ROOT/backend" && source .venv/bin/activate && exec uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 ) &
BACK=$!
( cd "$ROOT/dashboard" && exec npm run dev ) &
FRONT=$!
PIDS="$BACK $FRONT"

TUNLOG=""
if [ "$1" != "--no-tunnel" ]; then
  if command -v cloudflared >/dev/null 2>&1; then
    TUNLOG=$(mktemp)
    cloudflared tunnel --url http://localhost:5173 >"$TUNLOG" 2>&1 &
    PIDS="$PIDS $!"
  else
    echo "(cloudflared not installed: phone camera/Face ID needs https. Install once:  brew install cloudflared)"
  fi
fi
trap 'kill $PIDS 2>/dev/null; [ -n "$TUNLOG" ] && rm -f "$TUNLOG"; exit 0' INT TERM

sleep 6
echo "=============================================="
echo " Laptop        : http://localhost:5173"
echo " Phone (Wi-Fi) : http://$IP:5173   (no camera)"
if [ -n "$TUNLOG" ]; then
  for i in $(seq 1 20); do URL=$(grep -o 'https://[a-z0-9-]*\.trycloudflare\.com' "$TUNLOG" | head -1); [ -n "$URL" ] && break; sleep 1; done
  [ -n "$URL" ] && echo " Phone (https) : $URL   <- use this for Face ID" || echo " Tunnel        : not ready, see: cat $TUNLOG"
fi
echo "=============================================="
wait
