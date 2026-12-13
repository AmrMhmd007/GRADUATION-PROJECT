#!/usr/bin/env bash
# One command from the Mac: copy face_node to the Raspberry Pi, install, apply settings, restart, show the log.
# Usage:  ./deploy_pi.sh [user@host]      (default aiu@aiu.local)      It asks for the Pi password (twice).
set -euo pipefail
cd "$(dirname "$0")"
PI="${1:-aiu@aiu.local}"
rsync -a --delete --exclude __pycache__ --exclude tests --exclude .pytest_cache face_node/ "$PI:~/face_node/"
ssh -t "$PI" 'bash ~/face_node/pi_setup.sh'
