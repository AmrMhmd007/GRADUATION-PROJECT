#!/usr/bin/env bash
# Runs ON the Pi (called by deploy_pi.sh): install, apply the room/lock settings, restart, show the log.
set -e
cd "$(dirname "$0")"
sudo bash ./install.sh || true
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
