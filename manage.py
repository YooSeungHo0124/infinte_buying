"""슬롯 관리 CLI.

사용:
    python manage.py list                          # 슬롯 목록
    python manage.py add TQQQ-1 TQQQ 5000 40      # slot_id ticker seed split
    python manage.py status TQQQ-1 paused         # 상태 변경
    python manage.py init-headers                  # 헤더 초기화
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

SECRETS_PATH = Path(__file__).parent / ".streamlit" / "secrets.toml"


def _load_secrets() -> dict:
    try:
        import tomllib
        return tomllib.loads(SECRETS_PATH.read_text(encoding="utf-8"))
    except ImportError:
        pass
    # Python 3.10 fallback — 간단 파서 (중첩 섹션 처리)
    import re
    data: dict = {}
    section = data
    section_key = None
    for line in SECRETS_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = re.match(r'^\[(.+)\]$', line)
        if m:
            section_key = m.group(1)
            data[section_key] = {}
            section = data[section_key]
            continue
        m = re.match(r'^(\w+)\s*=\s*"(.*)"$', line, re.DOTALL)
        if m:
            section[m.group(1)] = m.group(2).replace('\\n', '\n')
    return data


def _get_client():
    from db.sheets_client import SheetsClient
    secrets = _load_secrets()
    gsheet_id = secrets.get("GSHEET_ID", "")
    sa = secrets.get("GOOGLE_SERVICE_ACCOUNT", {})
    if not gsheet_id or not sa:
        sys.exit("secrets.toml에 GSHEET_ID / GOOGLE_SERVICE_ACCOUNT 없음")
    return SheetsClient(spreadsheet_id=gsheet_id, service_account_json=dict(sa))


def cmd_init_headers():
    c = _get_client()
    c.ensure_headers()
    print("✓ config / history 시트 헤더 초기화 완료")


def cmd_list():
    c = _get_client()
    configs = c.fetch_all_configs()
    if not configs:
        print("슬롯 없음")
        return
    print(f"{'슬롯 ID':<12} {'종목':<6} {'시드':>8} {'분할':>5} {'상태':<10} {'진행률':>7} {'평단':>8} {'수량':>6}")
    print("-" * 70)
    for s in configs:
        print(f"{s.slot_id:<12} {s.ticker:<6} ${s.seed_usd:>7,.0f} {s.split:>5} "
              f"{s.status:<10} {s.progress_pct:>6.1f}% ${s.avg_price:>7.4f} {s.qty:>6}")


def cmd_add(slot_id: str, ticker: str, seed_usd: float, split: int):
    from db.models import SlotConfig
    c = _get_client()
    slot = SlotConfig(
        slot_id=slot_id,
        ticker=ticker,
        seed_usd=seed_usd,
        split=split,
        status="active",
        started_at=datetime.now().isoformat(timespec="seconds"),
    )
    c.upsert_config(slot)
    print(f"✓ 슬롯 추가: {slot_id} ({ticker} 시드=${seed_usd:,.0f} {split}분할)")


def cmd_status(slot_id: str, status: str):
    c = _get_client()
    c.update_config(slot_id, status=status)
    print(f"✓ {slot_id} → {status}")


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return

    cmd = args[0]
    if cmd == "init-headers":
        cmd_init_headers()
    elif cmd == "list":
        cmd_list()
    elif cmd == "add" and len(args) >= 5:
        cmd_add(args[1], args[2], float(args[3]), int(args[4]))
    elif cmd == "status" and len(args) >= 3:
        cmd_status(args[1], args[2])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
