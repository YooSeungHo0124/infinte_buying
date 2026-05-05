#!/bin/bash
# 1회 tick 실행 (수동 점검 / 페이퍼 시뮬용)
VENV_DIR="/data/venv/infinity"
PROJ_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -d "$VENV_DIR" ]; then
    echo "가상환경이 없습니다: bash setup.sh 먼저 실행"
    exit 1
fi

cd "$PROJ_DIR"
exec "$VENV_DIR/bin/python" -m engine.cli "$@"
