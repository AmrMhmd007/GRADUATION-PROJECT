#!/usr/bin/env bash
# One command from the Mac: copy face_node to the Raspberry Pi, install, set the room/lock settings (idempotent),
# restart the service and show the log.   Usage:  ./deploy_pi.sh [user@host]      (default aiu@aiu.local)
set -euo pipefail
cd "$(dirname "$0")"
PI="${1:-aiu@aiu.local}"
rsync -a --delete --exclude __pycache__ --exclude tests --exclude .pytest_cache face_node/ "$PI:~/face_node/"
ssh -t "$PI" 'bash -s' <<'REMOTE'
set -e
cd ~/face_node && sudo ./install.sh
ENVF=/etc/aiu-face-node/node.env
setkv() { sudo sed -i "/^$1=/d" "$ENVF"; echo "$1=$2" | sudo tee -a "$ENVF" >/dev/null; }
setkv AIU_LOCK_DRIVER gpio
setkv AIU_LOCK_GPIO_PIN 18
setkv AIU_LOCK_ACTIVE_HIGH false
setkv AIU_ROOM gpio
setkv AIU_MIN_FACE_WIDTH 45
setkv AIU_LIVENESS_SECONDS 8
sudo systemctl restart aiu-face-node
sleep 6
sudo journalctl -u aiu-face-node -n 25 --no-pager
REMOTE
