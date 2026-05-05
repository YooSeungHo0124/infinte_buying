"""1-tick 실행 CLI. 데몬과 수동 점검 양쪽에서 사용.

사용:
    # 페이퍼 (키 불필요, 가격 수동 주입)
    python -m engine.cli --broker paper --slot-id TQQQ-1 --seed 5000 --price 50.0 --prev 51.0

    # 드라이런 (주문·Sheets 기록 없이 계산만)
    python -m engine.cli --broker paper --slot-id TQQQ-1 --seed 5000 --price 50 --dry-run

    # 실 KIS (모의/실전은 KIS_ENV 환경변수)
    python -m engine.cli --broker kis --slot-id TQQQ-1 --seed 5000
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engine.slot_engine import run_slot_tick
from db.models import SlotConfig

REPORT_DIR = Path(__file__).resolve().parents[1] / "reports"
RULEBOOK_PATH = Path(__file__).resolve().parents[1] / "config" / "rulebook.json"


def _build_broker(name: str, *, ticker: str, price: float | None, prev: float | None,
                  starting_cash: float):
    if name == "paper":
        from broker.paper import PaperBroker
        b = PaperBroker(ticker=ticker, starting_cash=starting_cash)
        if price is not None:
            b.set_quote(ticker, price, prev)
        return b
    if name == "kis":
        from broker.kis import KisBroker
        return KisBroker()
    raise SystemExit(f"unknown broker: {name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--broker", choices=["paper", "kis"],
                    default=os.environ.get("BROKER", "paper"))
    ap.add_argument("--slot-id", default=os.environ.get("SLOT_ID", "TQQQ-1"),
                    help="슬롯 ID (예: TQQQ-1)")
    ap.add_argument("--ticker", default=os.environ.get("TICKER", "TQQQ"))
    ap.add_argument("--seed", type=float, default=float(os.environ.get("SEED_USD", 5000)))
    ap.add_argument("--split", type=int, default=int(os.environ.get("SPLIT", 40)))
    ap.add_argument("--price", type=float, default=None, help="paper 브로커용 현재가")
    ap.add_argument("--prev", type=float, default=None, help="paper 브로커용 전일종가")
    ap.add_argument("--starting-cash", type=float, default=10_000.0)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    logging.basicConfig(level=logging.INFO,
                        format="%(asctime)s [%(levelname)s] %(name)s %(message)s")

    broker = _build_broker(args.broker, ticker=args.ticker, price=args.price,
                           prev=args.prev, starting_cash=args.starting_cash)

    rulebook = json.loads(RULEBOOK_PATH.read_text(encoding="utf-8"))

    # CLI는 임시 슬롯 (Sheets 없이)
    slot = SlotConfig(
        slot_id=args.slot_id,
        ticker=args.ticker,
        seed_usd=args.seed,
        split=args.split,
    )

    rep = run_slot_tick(broker, slot, sheets=None, rulebook=rulebook, dry_run=args.dry_run)

    print(f"\n=== TICK {rep.at} ===")
    print(f" slot={rep.slot_id} cycle={rep.cycle_id} progress={rep.progress:.2%} "
          f"avg={rep.avg_price:.4f} qty={rep.qty} px={rep.quote_price:.4f} "
          f"1unit=${rep.one_unit_usd:.2f}")
    for a in rep.actions:
        print(f"  - {a.kind:<12} qty={a.qty} px={a.price} type={a.order_type} ({a.note})")

    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    out = REPORT_DIR / f"tick_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
    out.write_text(json.dumps(rep.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
    print(f" report: {out}")


if __name__ == "__main__":
    main()
