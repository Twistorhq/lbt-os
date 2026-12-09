#!/usr/bin/env bash
# TW-1825 Twistor Social local demo: ONE command from the repo root.
#
#   ./run-social-demo.sh
#
# Brings up the real Social backend (seeded in-memory demo store,
# SOCIAL_DEMO=1) on http://localhost:8000 and the Vite dev server
# on http://localhost:5173, then prints the demo page URL. Demo
# data only; production paths are never touched. Ctrl-C stops both.
#
# Prepared by Twistor Holdings LLC
set -euo pipefail
cd "$(dirname "$0")"

# --- backend -------------------------------------------------------------
cd backend
if [ ! -x .venv/bin/python ]; then
  echo "First run: creating backend/.venv and installing requirements..."
  python3 -m venv .venv
  .venv/bin/pip install -q -r requirements.txt
fi
SOCIAL_DEMO=1 .venv/bin/python run_social_demo.py &
BACKEND_PID=$!
cd ..

# --- frontend ------------------------------------------------------------
cd frontend
if [ ! -d node_modules ]; then
  echo "First run: npm install..."
  npm install
fi
npm run dev &
FRONTEND_PID=$!
cd ..

cleanup() {
  kill "$BACKEND_PID" "$FRONTEND_PID" 2>/dev/null || true
}
trap cleanup EXIT INT TERM

echo ""
echo "============================================================"
echo "  Twistor Social — local demo (real backend, demo data)"
echo "  Backend:  http://localhost:8000/health"
echo "  Open:     http://localhost:5173/social-demo.html"
echo "  Ctrl-C stops both servers."
echo "============================================================"
echo ""
wait
