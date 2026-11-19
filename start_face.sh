#!/bin/bash
# One command to run the whole project (backend + dashboard) on your network, with Face ID enabled.
#   ./start_face.sh            run
#   Ctrl+C                     stops everything it started
# First run installs what is missing (backend venv, face packages, dashboard packages).
#
# HTTPS: phone browsers only allow the camera on https:// pages. If `mkcert` is installed the script
# makes a certificate for this Mac's current IP automatically and serves BOTH backend and dashboard over
# https. Without mkcert it runs on plain http (fine for the Mac itself, not for the phone camera).
set -e
cd "$(dirname "$0")"
ROOT="$(pwd)"
BACKEND="$ROOT/Source Code/backend"
DASH="$ROOT/Source Code/dashboard"

# --- 0. This Mac's LAN IP ------------------------------------------------------------------------
LAN_IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
if [ -z "$LAN_IP" ]; then echo "No network IP found - using localhost only."; LAN_IP="localhost"; fi

# --- 1. MQTT broker (optional, same as start_lan.sh) -----------------------------------------------
if command -v mosquitto >/dev/null 2>&1 && ! pgrep -x mosquitto >/dev/null 2>&1; then
  echo "Starting mosquitto..."; mosquitto -d
fi

# --- 2. HTTPS certificate (optional) ---------------------------------------------------------------
CERT_DIR="$HOME/aiu-certs"; SCHEME="http"; SSL_ARGS=""; export VITE_DEV_HTTPS_CERT="" VITE_DEV_HTTPS_KEY=""
if command -v mkcert >/dev/null 2>&1; then
  mkdir -p "$CERT_DIR"
  CERT="$CERT_DIR/lan-$LAN_IP.pem"; KEY="$CERT_DIR/lan-$LAN_IP-key.pem"
  [ -f "$CERT" ] || mkcert -cert-file "$CERT" -key-file "$KEY" "$LAN_IP" localhost 127.0.0.1 >/dev/null 2>&1
  if [ -f "$CERT" ] && [ -f "$KEY" ]; then
    SCHEME="https"; SSL_ARGS="--ssl-keyfile $KEY --ssl-certfile $CERT"
    export VITE_DEV_HTTPS_CERT="$CERT" VITE_DEV_HTTPS_KEY="$KEY"
  fi
else
  echo "NOTE: mkcert not installed -> http only. The phone camera needs https:  brew install mkcert && mkcert -install"
fi

# --- 3. Free the ports (only if they are our own backend/dashboard) ----------------------------------
free_port() {
  for p in $(lsof -ti tcp:"$1" 2>/dev/null || true); do
    if ps -p "$p" -o command= 2>/dev/null | grep -Eq "uvicorn|vite|node"; then kill "$p" 2>/dev/null || true
    else echo "Port $1 is used by another program (pid $p) - not touching it."; exit 1; fi
  done
  sleep 1
}
free_port 8000; free_port 5173

# --- 4. Backend --------------------------------------------------------------------------------------
cd "$BACKEND"
if [ ! -d venv ]; then echo "Creating backend venv (first run)..."; python3 -m venv venv; fi
if ! ./venv/bin/python -c "import fastapi, uvicorn" >/dev/null 2>&1; then ./venv/bin/pip install -q -r requirements.txt; fi
if ! ./venv/bin/python -c "import dlib, numpy, PIL, face_recognition_models" >/dev/null 2>&1; then
  echo "Installing Face ID packages (first run, one minute)..."; ./venv/bin/pip install -q -r requirements-face.txt
fi
[ -f .env ] || { [ -f .env.example ] && cp .env.example .env && echo "Created .env from .env.example"; } || true
export FACE_EMBEDDING_PROVIDER=dlib          # turns Face ID camera enrollment on (environment wins over .env)
export FACE_STORE_ENROLLMENT_PHOTO=${FACE_STORE_ENROLLMENT_PHOTO:-true}   # keep ONE encrypted enrollment photo per profile (see consent text)
export PYTHONDONTWRITEBYTECODE=1
# shellcheck disable=SC2086
./venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 $SSL_ARGS > "$ROOT/backend.log" 2>&1 &
BACKEND_PID=$!
cleanup() { echo; echo "Stopping backend (pid $BACKEND_PID)..."; kill "$BACKEND_PID" 2>/dev/null || true; }
trap cleanup EXIT

# Wait until the backend answers /health (or show why it failed).
for i in $(seq 1 40); do
  if curl -ks "$SCHEME://127.0.0.1:8000/health" >/dev/null 2>&1; then break; fi
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then echo "Backend failed to start:"; tail -n 25 "$ROOT/backend.log"; exit 1; fi
  sleep 0.5
done
if ! curl -ks "$SCHEME://127.0.0.1:8000/health" >/dev/null 2>&1; then echo "Backend not answering - see backend.log"; tail -n 25 "$ROOT/backend.log"; exit 1; fi
FACE=$(curl -ks "$SCHEME://127.0.0.1:8000/health" >/dev/null 2>&1 && ./venv/bin/python -c "from app.services import aiu_face_core as c; print('ready' if c.engine_available() else 'NOT available (check requirements-face.txt)')" 2>/dev/null || echo "unknown")

# --- 5. Dashboard ------------------------------------------------------------------------------------
cd "$DASH"
[ -d node_modules ] || { echo "Installing dashboard packages (first run)..."; npm ci --silent; }
echo ""
echo "=================================================================="
echo " Open on this Mac : $SCHEME://localhost:5173"
echo " Open on phone    : $SCHEME://$LAN_IP:5173   (same Wi-Fi/hotspot)"
echo " Backend / API    : $SCHEME://$LAN_IP:8000    (Pi uses this address)"
echo " Face ID engine   : $FACE"
[ "$SCHEME" = "http" ] && echo " (http: phone camera will be blocked - install mkcert for https)"
echo " Ctrl+C stops everything.  Backend log: backend.log"
echo "=================================================================="
echo ""
VITE_API_BASE_URL="$SCHEME://$LAN_IP:8000" npm run dev -- --host
