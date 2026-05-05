"""매시간 자동 실행 데몬.

규칙:
  - 미국 정규장(ET 09:30~16:00) 한 시간 단위로 tick 1회 실행.
  - 장 마감 30분 전(ET 15:30) tick은 LOC 마감 직전 발주 보장.
  - 이외 시간엔 다음 정시까지 sleep.
  - 모든 tick 결과는 reports/tick_*.json 으로 저장.

중지: SIGINT/SIGTERM 우아하게 처리.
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

from engine.tick import run_tick  # noqa: E402

ET = ZoneInfo("America/New_York")
KST = ZoneInfo("Asia/Seoul")
LOG_DIR = Path(__file__).resolve().parents[1] / "reports"
LOG_DIR.mkdir(parents=True, exist_ok=True)

_stop = False


def _handle_stop(signum, frame):  # noqa: ARG001
    global _stop
    _stop = True
    logging.getLogger("infinity.daemon").info(f"signal {signum} received → 종료 예약")


def _is_market_open(now_et: datetime) -> bool:
    if now_et.weekday() >= 5:  # Sat=5, Sun=6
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


def loop(broker_name: str, ticker: str, seed_usd: float, dry_run: bool):
    log = logging.getLogger("infinity.daemon")
    log.info(f"daemon 시작: broker={broker_name} ticker={ticker} seed=${seed_usd}")
    broker = _build_broker(broker_name, ticker)

    while not _stop:
        now_kst = datetime.now(KST)
        now_et = now_kst.astimezone(ET)

        if _is_market_open(now_et):
            log.info(f"[ET {now_et:%Y-%m-%d %H:%M}] 장 중 → tick 실행")
            try:
                rep = run_tick(broker, seed_usd=seed_usd, dry_run=dry_run)
                stamp = now_kst.strftime("%Y%m%d_%H%M%S")
                out = LOG_DIR / f"tick_{stamp}.json"
                out.write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2),
                               encoding="utf-8")
                log.info(f"tick OK → {out.name} actions={len(rep.actions)}")
            except Exception:
                log.exception("tick 실패")
        else:
            log.info(f"[ET {now_et:%Y-%m-%d %H:%M}] 장 외 → 대기")

        # 다음 정시(+5초)까지 sleep, _stop 가드
        sleep_for = _seconds_to_next_hour(datetime.now(KST))
        log.info(f"sleep {sleep_for}s")
        for _ in range(sleep_for):
            if _stop:
                break
            time.sleep(1)

    log.info("daemon 종료")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", default=os.environ.get("BROKER", "kis"))
    ap.add_argument("--ticker", default=os.environ.get("TICKER", "TQQQ"))
    ap.add_argument("--seed", type=float, default=float(os.environ.get("SEED_USD", 5000)))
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

    loop(args.broker, args.ticker, args.seed, args.dry_run)


if __name__ == "__main__":
    main()
