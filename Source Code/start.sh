#!/bin/bash
# Starts EVERYTHING together: backend :8000 + dashboard :5173 + Cloudflare https tunnel (phone camera / Face ID).
# Face ID is switched on, and a node key for the Raspberry Pi is created once and kept.
#   ./start.sh               run all
#   ./start.sh --no-tunnel   without the tunnel
#   Ctrl+C                   stops everything
cd "$(dirname "$0")"
ROOT="$PWD"
LOG="$ROOT/backend.log"; TUNLOG="$ROOT/tunnel.log"; URLFILE="$ROOT/tunnel_url.txt"
rm -f "$URLFILE" "$TUNLOG"

# 1) first run / new packages: installed automatically
if [ ! -d backend/.venv ] || [ ! -d dashboard/node_modules ]; then ./setup.sh || exit 1; fi
( cd backend && source .venv/bin/activate && pip install -q -r requirements.txt ) >/dev/null 2>&1
if ! ( cd backend && .venv/bin/python -c "import dlib, numpy, PIL, face_recognition_models" ) >/dev/null 2>&1; then
  echo "Installing Face ID packages (first time, about a minute)..."
  ( cd backend && source .venv/bin/activate && pip install -q -r requirements-face.txt ) >/dev/null 2>&1 || echo "  (Face ID packages could not be installed - Face ID setup will be unavailable)"
fi
if [ "$1" != "--no-tunnel" ] && ! command -v cloudflared >/dev/null 2>&1 && command -v brew >/dev/null 2>&1; then
  echo "Installing cloudflared (one time)..."; brew install cloudflared >/dev/null 2>&1 || true
fi

# 2) free the ports from an old run
for P in 8000 5173; do PID=$(lsof -ti tcp:$P 2>/dev/null || true); [ -n "$PID" ] && kill $PID 2>/dev/null; done
pkill -f "cloudflared tunnel --url" 2>/dev/null
sleep 1

# 3) Face ID on + a stable key for the Raspberry Pi door node (kept in backend/.face_node_key, git-ignored)
KEYFILE="$ROOT/backend/.face_node_key"
[ -f "$KEYFILE" ] || ( umask 077; python3 -c "import secrets;print(secrets.token_urlsafe(32))" > "$KEYFILE" )
export FACE_NODE_API_KEY="${FACE_NODE_API_KEY:-$(cat "$KEYFILE")}"
export FACE_EMBEDDING_PROVIDER=dlib
export FACE_STORE_ENROLLMENT_PHOTO="${FACE_STORE_ENROLLMENT_PHOTO:-true}"
export PYTHONDONTWRITEBYTECODE=1

IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || echo "<your-mac-ip>")

( cd "$ROOT/backend" && source .venv/bin/activate && exec uvicorn app.main:app --reload --host 0.0.0.0 --port 8000 ) >"$LOG" 2>&1 &
BACK=$!
( cd "$ROOT/dashboard" && exec npm run dev ) &
FRONT=$!
PIDS="$BACK $FRONT"

if [ "$1" != "--no-tunnel" ]; then
  if command -v cloudflared >/dev/null 2>&1; then
    cloudflared tunnel --url http://localhost:5173 >"$TUNLOG" 2>&1 &
    PIDS="$PIDS $!"
  else
    echo "(cloudflared is not installed: the phone camera needs https.  Install:  brew install cloudflared)"
  fi
fi
trap 'kill $PIDS 2>/dev/null; exit 0' INT TERM

banner() {
  echo ""
  echo "=================================================================="
  echo " Laptop         : http://localhost:5173"
  echo " Phone (Wi-Fi)  : http://$IP:5173        (no camera over plain http)"
  [ -n "$1" ] && echo " Phone (https)  : $1     <- OPEN THIS ONE for Face ID"
  echo " Pi backend URL : http://$IP:8000"
  echo " Pi node key    : run  cat \"$KEYFILE\""
  echo " Logs           : $LOG"
  echo "=================================================================="
  echo ""
}

# print the banner now, and again (with the tunnel link) the moment the tunnel is ready
sleep 7; banner ""
if [ "$1" != "--no-tunnel" ] && [ -f "$TUNLOG" ]; then
  (
    for i in $(seq 1 90); do
      URL=$(grep -o 'https://[a-zA-Z0-9-]*\.trycloudflare\.com' "$TUNLOG" 2>/dev/null | head -1)
      if [ -n "$URL" ]; then echo "$URL" > "$URLFILE"; banner "$URL"; exit 0; fi
      sleep 1
    done
    echo ""; echo "!! The https tunnel did not come up in 90 s. Last lines of its log:"; tail -n 8 "$TUNLOG"; echo "   Try again, or run ./start.sh --no-tunnel"
  ) &
fi
wait
