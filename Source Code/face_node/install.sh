#!/bin/bash
# AIU face door node - one-step installer for Raspberry Pi OS (64-bit, Bookworm).
#
#   1) copy this folder to the Pi:   scp -r face_node pi@<pi-ip>:~/
#   2) on the Pi:                    cd ~/face_node && sudo ./install.sh
#
# It asks 5 questions, installs everything, starts the service and checks the connection.
# Safe to run again (updates the code, keeps your settings unless you answer new values).
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "Run with sudo:  sudo ./install.sh"; exit 1; }

SRC="$(cd "$(dirname "$0")" && pwd)"
APP=/opt/aiu-face-node
CONF=/etc/aiu-face-node
STATE=/var/lib/aiu-face-node
ENVF="$CONF/node.env"
KEYF="$CONF/node.key"

ask() { local prompt="$1" default="${2:-}" var; read -r -p "$prompt${default:+ [$default]}: " var; echo "${var:-$default}"; }

echo "== AIU face door node installer =="
old() { [ -f "$ENVF" ] && grep -E "^$1=" "$ENVF" | head -1 | cut -d= -f2- || true; }

URL=$(ask "Backend address (the Mac running the software)" "$(old AIU_BACKEND_URL)")
[ -n "$URL" ] || { echo "Backend address is required, e.g. http://172.20.10.4:8000"; exit 1; }
DOOR=$(ask "Door code (exactly as in the dashboard, e.g. LAB301)" "$(old AIU_DOOR_CODE)")
[ -n "$DOOR" ] || { echo "Door code is required"; exit 1; }
CAM=$(ask "Camera: picamera2 (Pi Camera) or opencv (USB)" "$(old AIU_CAMERA)"); CAM=${CAM:-picamera2}
LOCK=$(ask "Lock: dryrun (nothing is driven - safe test) or gpio (relay)" "$(old AIU_LOCK_DRIVER)"); LOCK=${LOCK:-dryrun}
if [ -f "$KEYF" ]; then
  read -r -s -p "Node key (press Enter to keep the saved one): " KEY; echo
else
  read -r -s -p "Node key (FACE_NODE_API_KEY from the Mac; input is hidden): " KEY; echo
fi
[ -n "${KEY:-}" ] || [ -f "$KEYF" ] || { echo "Node key is required"; exit 1; }

echo "-- installing system packages"
apt-get update -qq
apt-get install -y -qq python3-venv python3-pip python3-picamera2 python3-libcamera python3-lgpio python3-gpiozero curl >/dev/null

echo "-- creating user and folders"
id aiu >/dev/null 2>&1 || useradd -r -m -s /usr/sbin/nologin aiu
usermod -aG video,gpio aiu 2>/dev/null || usermod -aG video aiu
install -d -m 755 "$APP"
install -d -m 750 -o aiu -g aiu "$CONF"
install -d -m 700 -o aiu -g aiu "$STATE"

echo "-- copying program files"
cp "$SRC"/*.py "$SRC"/requirements.txt "$APP"/
chown -R root:root "$APP"; chmod -R go-w,a+rX "$APP"   # readable by the service user whatever the copied files' modes were

echo "-- installing Python packages (first time takes a few minutes)"
[ -d "$APP/venv" ] || python3 -m venv --system-site-packages "$APP/venv"
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/requirements.txt"

echo "-- writing settings"
if [ -n "${KEY:-}" ]; then ( umask 077; printf '%s\n' "$KEY" > "$KEYF" ); fi
chown aiu:aiu "$KEYF"; chmod 600 "$KEYF"
cat > "$ENVF" <<EOF
AIU_BACKEND_URL=$URL
AIU_DOOR_CODE=$DOOR
AIU_NODE_ID=face-door-$DOOR
AIU_NODE_KEY_FILE=$KEYF
AIU_CAMERA=$CAM
AIU_LIVENESS_MODE=blink
AIU_LIVE_VIEW=on
AIU_LOCK_DRIVER=$LOCK
AIU_SYNC_SECONDS=15
AIU_TEMPLATE_CACHE=$STATE/templates.enc
AIU_PROFILE_DIR=$STATE/profiles
EOF
chown aiu:aiu "$ENVF"; chmod 640 "$ENVF"

echo "-- checking the connection to the backend"
CODE=$(curl -ks -o /dev/null -w '%{http_code}' --max-time 8 "$URL/health" || true)
[ "$CODE" = "200" ] && echo "   backend reachable: OK" || echo "   WARNING: backend /health answered '$CODE' (is the Mac software running? same network?)"
KCODE=$(curl -ks -o /dev/null -w '%{http_code}' --max-time 8 -H "X-Node-Key: $(cat "$KEYF")" "$URL/api/face/node/templates" || true)
case "$KCODE" in 200) echo "   node key accepted: OK";; 403) echo "   WARNING: the backend rejected the node key (wrong key, or FACE_NODE_API_KEY not set on the Mac)";; *) echo "   node key check inconclusive (HTTP $KCODE)";; esac

echo "-- installing and starting the service"
cp "$SRC/aiu-face-node.service" /etc/systemd/system/aiu-face-node.service
systemctl daemon-reload
systemctl enable aiu-face-node >/dev/null 2>&1
systemctl restart aiu-face-node
sleep 6

echo
systemctl --no-pager --lines=0 status aiu-face-node | head -4 || true
echo
echo "Done. Useful commands:"
echo "  sudo journalctl -u aiu-face-node -f          live log (who was recognised, sync results)"
echo "  sudo ls -R $STATE/profiles                    the profile folders (one per Doctor/TA, e.g. TA-00007)"
echo "  sudo systemctl restart aiu-face-node         sync right now / apply changed settings"
echo "  sudo nano $ENVF                              change settings (then restart)"
[ "$LOCK" = "dryrun" ] && echo "NOTE: lock is in dryrun mode - the log shows 'door would unlock' but no relay is driven."
