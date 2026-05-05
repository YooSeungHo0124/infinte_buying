#!/bin/bash
PROJ_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PID_FILE="$PROJ_DIR/state/daemon.pid"

if [ ! -f "$PID_FILE" ]; then
    echo "PID 파일 없음. 실행 중이 아닐 수 있음."
    exit 0
fi

PID=$(cat "$PID_FILE")
if kill -0 "$PID" 2>/dev/null; then
    kill "$PID"
    echo "SIGTERM 전송: PID $PID"
    for _ in 1 2 3 4 5; do
        sleep 1
        kill -0 "$PID" 2>/dev/null || break
    done
    if kill -0 "$PID" 2>/dev/null; then
        echo "강제 종료: SIGKILL"
        kill -9 "$PID"
    fi
fi
rm -f "$PID_FILE"
echo "중지 완료"
