#!/bin/bash
# 라오어 ↔ 제자 대화 실행 → config/rulebook.json 산출
VENV_DIR="/data/venv/infinity"
PROJ_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

if [ ! -d "$VENV_DIR" ]; then
    echo "가상환경이 없습니다: bash setup.sh 먼저 실행"
    exit 1
fi

cd "$PROJ_DIR"
exec "$VENV_DIR/bin/python" -m agents.dialogue "$@"
