#!/bin/bash
# One-time install (safe to re-run any time). Usage:  ./setup.sh
set -e
cd "$(dirname "$0")"
echo "== Backend =="
cd backend
[ -d .venv ] || python3 -m venv .venv
source .venv/bin/activate
pip install -q -r requirements.txt
cd ..
echo "== Dashboard =="
cd dashboard
npm install --silent
echo "Done. Start everything with:  ./start.sh"
