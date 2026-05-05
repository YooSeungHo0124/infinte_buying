#!/bin/bash
# 멀티슬롯 데몬 시작 (백그라운드, nohup)
PROJ_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$PROJ_DIR/state/daemon.pid"
LOG_FILE="$PROJ_DIR/reports/daemon.log"

mkdir -p "$PROJ_DIR/state" "$PROJ_DIR/reports"

if [ -f "$PID_FILE" ] && kill -0 "$(cat "$PID_FILE")" 2>/dev/null; then
    echo "이미 실행 중: PID $(cat "$PID_FILE")"
    exit 0
fi

cd "$PROJ_DIR"
nohup python3 -m daemon.multi_slot_runner "$@" >> "$LOG_FILE" 2>&1 &
echo $! > "$PID_FILE"
echo "데몬 시작: PID $(cat "$PID_FILE")  (log: $LOG_FILE)"
