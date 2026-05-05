"""멀티슬롯 자동매매 데몬.

- Google Sheets config 시트에서 status=="active" 슬롯을 읽어 매시간 tick 실행.
- 슬롯별 에러 격리 (한 슬롯 실패해도 나머지 계속).
- 미국 정규장(ET 09:30~16:00) 에만 동작.
- SIGINT/SIGTERM 우아하게 처리.

시작:
    bash start.sh --broker kis
    bash start.sh --broker paper --dry-run
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.slot_engine import run_slot_tick  # noqa: E402

ET = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")

BASE_DIR = Path(__file__).resolve().parents[1]
LOG_DIR = BASE_DIR / "reports"
STATE_DIR = BASE_DIR / "state"
RULEBOOK_PATH = BASE_DIR / "config" / "rulebook.json"
PID_FILE = STATE_DIR / "daemon.pid"

LOG_DIR.mkdir(parents=True, exist_ok=True)
STATE_DIR.mkdir(parents=True, exist_ok=True)

_stop = False


def _handle_stop(signum, frame):  # noqa: ARG001
    global _stop
    _stop = True
    logging.getLogger("infinity.daemon").info("signal %d → 종료 예약", signum)


def _is_market_open(now_et: datetime) -> bool:
    if now_et.weekday() >= 5:
        return False
    open_t = now_et.replace(hour=9, minute=30, second=0, microsecond=0)
    close_t = now_et.replace(hour=16, minute=0, second=0, microsecond=0)
    return open_t <= now_et <= close_t


def _seconds_to_next_hour(now: datetime) -> int:
    nxt = (now + timedelta(hours=1)).replace(minute=0, second=5, microsecond=0)
    return max(5, int((nxt - now).total_seconds()))


def _build_broker(name: str, ticker: str):
    if name == "paper":
        from broker.paper import PaperBroker
        return PaperBroker(ticker=ticker)
    from broker.kis import KisBroker
    return KisBroker()


def _build_sheets():
    """환경변수에서 SheetsClient 생성. 없으면 None 반환 (dry_run 모드용)."""
    gsheet_id = os.environ.get("GSHEET_ID")
    sa_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not gsheet_id or not sa_json:
        return None
    from db.sheets_client import SheetsClient
    return SheetsClient(spreadsheet_id=gsheet_id, service_account_json=sa_json)


def loop(broker_name: str, dry_run: bool, sheets_client=None):
    log = logging.getLogger("infinity.daemon")
    rulebook = json.loads(RULEBOOK_PATH.read_text(encoding="utf-8"))
    log.info("daemon 시작: broker=%s dry_run=%s sheets=%s",
             broker_name, dry_run, "yes" if sheets_client else "no (env 없음)")

    while not _stop:
        now_et = datetime.now(ET)

        if _is_market_open(now_et):
            log.info("[ET %s] 장 중 → 슬롯 순회", now_et.strftime("%Y-%m-%d %H:%M"))
            _run_all_slots(broker_name, rulebook, sheets_client, dry_run, log)
        else:
            log.info("[ET %s] 장 외 → 대기", now_et.strftime("%Y-%m-%d %H:%M"))

        sleep_for = _seconds_to_next_hour(datetime.now(ET))
        log.info("sleep %ds", sleep_for)
        for _ in range(sleep_for):
            if _stop:
                break
            time.sleep(1)

    log.info("daemon 종료")


def _run_all_slots(broker_name: str, rulebook: dict, sheets_client, dry_run: bool, log):
    if sheets_client is None:
        log.warning("SheetsClient 없음 — 슬롯을 불러올 수 없습니다 (GSHEET_ID/GOOGLE_SERVICE_ACCOUNT_JSON 설정 확인)")
        return

    try:
        configs = sheets_client.fetch_all_configs()
    except Exception:
        log.exception("fetch_all_configs 실패")
        return

    active = [c for c in configs if c.status == "active"]
    log.info("활성 슬롯 %d개", len(active))

    for slot in active:
        try:
            broker = _build_broker(broker_name, slot.ticker)
            rep = run_slot_tick(broker, slot, sheets_client, rulebook, dry_run=dry_run)
            stamp = datetime.now(ET).strftime("%Y%m%d_%H%M%S")
            out = LOG_DIR / f"tick_{slot.slot_id}_{stamp}.json"
            out.write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2),
                           encoding="utf-8")
            log.info("slot=%s OK → actions=%d  report=%s", slot.slot_id, len(rep.actions), out.name)
        except Exception:
            log.exception("slot=%s tick 실패 — 다음 슬롯으로 계속", slot.slot_id)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", default=os.environ.get("BROKER", "kis"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--log", default=str(LOG_DIR / "daemon.log"))
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s %(message)s",
        handlers=[logging.FileHandler(args.log, encoding="utf-8"),
                  logging.StreamHandler(sys.stdout)],
    )
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    PID_FILE.write_text(str(os.getpid()))

    try:
        sheets = _build_sheets()
        loop(args.broker, args.dry_run, sheets)
    finally:
        PID_FILE.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
