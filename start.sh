#!/bin/sh
set -eu

if [ "${SEED_SAMPLE_COURSES:-0}" = "1" ]; then
  python seed.py
fi

exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --proxy-headers
