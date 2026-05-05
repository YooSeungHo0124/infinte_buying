#!/bin/bash
set -euo pipefail

# Infinity 무한매수법 자동매매 셋업
VENV_DIR="/data/venv/infinity"
PROJ_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export TMPDIR=/data/tmp
export PIP_CACHE_DIR=/data/cache/pip
mkdir -p "$TMPDIR" "$PIP_CACHE_DIR"

if [ ! -d "$VENV_DIR" ]; then
    echo "[setup] 가상환경 생성: $VENV_DIR"
    python3 -m venv "$VENV_DIR"
fi

"$VENV_DIR/bin/pip" install --upgrade pip
"$VENV_DIR/bin/pip" install -r "$PROJ_DIR/requirements.txt"

# 자격증명 템플릿 자동 생성
"$VENV_DIR/bin/python" - <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, str(Path("/data/ollama/Infinity")))
from broker.credentials import write_template_if_missing
p = write_template_if_missing()
print(f"[setup] credentials template: {p}")
PY

echo
echo "[setup] 완료"
echo "  - KIS 키 입력: /data/ollama/Infinity/config/credentials.json"
echo "  - 페이퍼 단발 실행: bash $PROJ_DIR/run_tick.sh --broker paper --price 50 --prev 51"
echo "  - 데몬 시작:        bash $PROJ_DIR/start.sh"
