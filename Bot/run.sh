#!/bin/bash
# ClinicLayer Reddit Bot — launcher
# Activates venv if present, then starts the bot in scheduled mode.

BOT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$BOT_DIR"

# Use venv if it exists, otherwise fall back to system python3
if [ -f "$BOT_DIR/venv/bin/activate" ]; then
    source "$BOT_DIR/venv/bin/activate"
fi

exec python3 main.py --schedule 2>&1
