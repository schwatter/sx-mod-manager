#!/usr/bin/env bash
# SX Mod Manager – Starter für die Batocera-Ports-Liste
# Liegt in /userdata/roms/ports/, die App selbst in /userdata/system/sx-mod-manager/

APP_DIR=/userdata/system/sx-mod-manager
LOG=/userdata/system/logs/sx-mod-manager.log

export DISPLAY="${DISPLAY:-:0.0}"
export PYTHONPATH="$APP_DIR/libs${PYTHONPATH:+:$PYTHONPATH}"
export PYTHONUNBUFFERED=1

mkdir -p "$(dirname "$LOG")"
cd "$APP_DIR" || { echo "Ordner fehlt: $APP_DIR" >"$LOG"; exit 1; }
exec python3 sx_mod_manager.py >"$LOG" 2>&1
