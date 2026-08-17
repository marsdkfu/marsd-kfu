#!/usr/bin/env sh
set -eu
: "${PORT:=8000}"
: "${DB_PATH:=/data/hr_decision.db}"
mkdir -p "$(dirname "$DB_PATH")"
python init_db.py
if [ "${LOAD_DEMO_DATA:-0}" = "1" ]; then
  python seed_v7_demo.py
fi
exec gunicorn --bind "0.0.0.0:${PORT}" --workers "${WEB_CONCURRENCY:-2}" --threads 2 --timeout 60 app:app
