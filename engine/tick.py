"""무한매수법 1-tick 엔진.

매 호출 시:
  1) 룰북/상태/잔고 로딩
  2) 사이클 진행률 계산
  3) 어제 남은 LOC 주문 취소 (중복 방지)
  4) 오늘 큰수/작은수 LOC 매수 주문 발주
  5) v2.1 분할매도 LOC/지정가 주문 발주
  6) 쿼터 손절 조건 체크
  7) 상태 저장 + 액션 로그 반환
"""

from __future__ import annotations

import json
import logging
import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from .formula import evaluate
from .state import CycleState, load_state, reset_cycle, save_state

ET = ZoneInfo("America/New_York")

log = logging.getLogger("infinity.engine")

RULEBOOK_PATH = Path(__file__).resolve().parents[1] / "config" / "rulebook.json"


class Broker(Protocol):
    def get_quote(self, ticker: str): ...
    def get_cash(self) -> float: ...
    def get_position(self, ticker: str): ...
    def place_buy(self, ticker: str, qty: int, price: float | None, order_type: str = "LIMIT"): ...
    def place_sell(self, ticker: str, qty: int, price: float | None, order_type: str = "LIMIT"): ...
    def get_pending(self, ticker: str | None = None): ...
    def cancel(self, ref) -> None: ...


@dataclass
class TickAction:
    kind: str       # "BUY" | "SELL" | "CANCEL" | "SKIP" | "QUARTER_CUT" | "RESET"
    ticker: str
    qty: float
    price: float | None
    order_type: str | None
    note: str = ""


@dataclass
class TickReport:
    at: str
    ticker: str
    cycle_id: int
    progress: float
    avg_price: float
    qty: float
    quote_price: float
    actions: list[TickAction]
    seed_usd: float
    one_unit_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "at": self.at,
            "ticker": self.ticker,
            "cycle_id": self.cycle_id,
            "progress": self.progress,
            "avg_price": self.avg_price,
            "qty": self.qty,
            "quote_price": self.quote_price,
            "seed_usd": self.seed_usd,
            "one_unit_usd": self.one_unit_usd,
            "actions": [a.__dict__ for a in self.actions],
        }


def load_rulebook() -> dict:
    return json.loads(RULEBOOK_PATH.read_text(encoding="utf-8"))


def _floor_qty(usd_amount: float, price: float) -> int:
    if price <= 0:
        return 0
    return max(0, int(math.floor(usd_amount / price)))


def run_tick(broker: Broker, *, seed_usd: float, dry_run: bool = False) -> TickReport:
    rb = load_rulebook()
    ticker: str = rb["ticker"]
    split: int = int(rb["split"])

    state = load_state()
    quote = broker.get_quote(ticker)
    pos = broker.get_position(ticker)

    # 외부 잔고가 권위. state는 회차 카운터의 진실.
    avg = pos.avg_price or state.avg_price
    qty = pos.qty
    progress = state.progress_units / split  # 0.0 ~ 1.0+

    # ET 기준 영업일이 같으면 "오늘은 이미 발주함" → 주문 갱신만 하고 진행은 멈춤
    today_et = datetime.now(ET).strftime("%Y-%m-%d")
    is_new_trading_day = state.last_order_et_date != today_et

    one_unit_usd = seed_usd / split
    actions: list[TickAction] = []

    log.info(f"tick: cycle={state.cycle_id} progress={progress:.2%} "
             f"avg={avg:.4f} qty={qty} px={quote.price:.4f}")

    # ── (1) 기존 미체결 주문 취소 (중복 방지) ──
    for ref in broker.get_pending(ticker):
        actions.append(TickAction("CANCEL", ticker, ref.qty, ref.price, ref.order_type,
                                  f"prev_order {ref.side} {ref.order_id}"))
        if not dry_run:
            try:
                broker.cancel(ref)
            except Exception as e:  # 페이퍼/실거래 모두 방어
                log.warning(f"cancel 실패: {e}")

    # ── (2) 쿼터 손절 체크 ──
    qcut = rb.get("quarter_cut") or {}
    if qcut and progress >= 1.0 and qty > 0:
        sell_qty = max(1, int(math.floor(qty * float(qcut["sell_ratio"]))))
        actions.append(TickAction("QUARTER_CUT", ticker, sell_qty, quote.price, "MARKET",
                                  "progress>=100% & no take-profit"))
        if not dry_run:
            broker.place_sell(ticker, sell_qty, None, "MARKET")
        if qcut.get("reset_cycle", True):
            actions.append(TickAction("RESET", ticker, 0, None, None,
                                      f"after quarter cut #{state.quarter_cuts+1}"))
            state.quarter_cuts += 1
            state = reset_cycle(state, keep_position=True, reason="quarter_cut")
        else:
            state.progress_units = 0.0
            save_state(state)
        # 손절 후 같은 tick에서는 더 이상 주문 안냄
        return _finish(ticker, state, quote, actions, seed_usd, one_unit_usd)

    # ── (3) 오늘 매수 주문 (큰수 + 작은수) ──
    db = rb["daily_buy"]
    big = db["big"]
    small = db["small"]

    vars_ctx = {
        "avg": avg if avg > 0 else quote.prev_close,
        "prev_close": quote.prev_close,
        "price": quote.price,
        "progress": progress,
    }

    big_units = float(big["size_ratio"])    # 0.5
    small_units = float(small["size_ratio"])

    # USD 기준 1회차 분할금
    big_usd = one_unit_usd * big_units
    small_usd = one_unit_usd * small_units

    big_price = evaluate(big["price_formula"], vars_ctx)
    small_price = evaluate(small["price_formula"], vars_ctx)

    big_qty = _floor_qty(big_usd, big_price)
    small_qty = _floor_qty(small_usd, small_price)

    if big_qty > 0:
        note = "big_lot" + ("" if is_new_trading_day else " (re-issue same day)")
        actions.append(TickAction("BUY", ticker, big_qty, big_price,
                                  big.get("order_type", "LOC"), note))
        if not dry_run:
            broker.place_buy(ticker, big_qty, big_price, big.get("order_type", "LOC"))
        if is_new_trading_day:
            state.progress_units += big_units
    else:
        actions.append(TickAction("SKIP", ticker, 0, big_price, big.get("order_type", "LOC"),
                                  "big qty 0 (price/seed)"))

    if small_qty > 0:
        note = "small_lot" + ("" if is_new_trading_day else " (re-issue same day)")
        actions.append(TickAction("BUY", ticker, small_qty, small_price,
                                  small.get("order_type", "LOC"), note))
        if not dry_run:
            broker.place_buy(ticker, small_qty, small_price, small.get("order_type", "LOC"))
        if is_new_trading_day:
            state.progress_units += small_units
    else:
        actions.append(TickAction("SKIP", ticker, 0, small_price, small.get("order_type", "LOC"),
                                  "small qty 0 (price/seed)"))

    # 오늘 분 발주 마감 표시 (재발주는 진행률에 영향 없음)
    state.last_order_et_date = today_et

    # ── (4) 매도 분할 주문 (보유 수량 있을 때만) ──
    sell_rules = rb["sell"]
    threshold = float(sell_rules.get("half_threshold_progress", 0.5))
    legs = sell_rules["second_half" if progress > threshold else "first_half"]

    if qty > 0:
        for leg in legs:
            ratio = float(leg["ratio"])
            sell_qty = max(0, int(math.floor(qty * ratio)))
            if sell_qty == 0:
                continue
            sell_price = evaluate(leg["trigger_formula"], vars_ctx)
            actions.append(TickAction("SELL", ticker, sell_qty, sell_price,
                                      leg.get("order_type", "LIMIT_NEXT_DAY"),
                                      f"{'후반' if progress>threshold else '전반'}전 leg"))
            if not dry_run:
                broker.place_sell(ticker, sell_qty, sell_price, leg.get("order_type", "LIMIT_NEXT_DAY"))

    save_state(state)
    return _finish(ticker, state, quote, actions, seed_usd, one_unit_usd)


def _finish(ticker, state: CycleState, quote, actions, seed_usd, one_unit_usd) -> TickReport:
    state.last_tick_at = datetime.now().isoformat(timespec="seconds")
    save_state(state)
    return TickReport(
        at=state.last_tick_at,
        ticker=ticker,
        cycle_id=state.cycle_id,
        progress=state.progress_units / load_rulebook()["split"],
        avg_price=state.avg_price,
        qty=state.qty,
        quote_price=quote.price,
        actions=actions,
        seed_usd=seed_usd,
        one_unit_usd=one_unit_usd,
    )
