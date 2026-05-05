"""슬롯 기반 무한매수법 1-tick 엔진.

run_slot_tick() 은 단일 슬롯에 대해 한 번의 의사결정을 수행하고
결과를 Google Sheets에 기록한다.

tick 흐름:
  1) 브로커 잔고 조회 (권위적 소스)
  2) 쿼터 손절 조건 체크 (progress ≥ 1.0)
  3) 기존 미체결 주문 취소
  4) 오늘 큰수/작은수 LOC 매수 주문 발주
  5) v2.1 분할매도 주문 발주
  6) SlotConfig → Sheets update_config()
  7) 각 TickAction → TradeRecord → Sheets append_trade_record()
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol
from zoneinfo import ZoneInfo

from .formula import evaluate
from db.models import SlotConfig, TradeRecord

ET = ZoneInfo("America/New_York")
log = logging.getLogger("infinity.engine")


class Broker(Protocol):
    def get_quote(self, ticker: str): ...
    def get_cash(self) -> float: ...
    def get_position(self, ticker: str): ...
    def place_buy(self, ticker: str, qty: int, price: float | None, order_type: str = "LIMIT"): ...
    def place_sell(self, ticker: str, qty: int, price: float | None, order_type: str = "LIMIT"): ...
    def get_pending(self, ticker: str | None = None): ...
    def cancel(self, ref) -> None: ...


class SheetsClientProtocol(Protocol):
    def update_config(self, slot_id: str, **updates: Any) -> None: ...
    def append_trade_record(self, record: TradeRecord) -> None: ...


@dataclass
class TickAction:
    kind: str           # "BUY" | "SELL" | "CANCEL" | "SKIP" | "QUARTER_CUT" | "RESET"
    ticker: str
    qty: float
    price: float | None
    order_type: str | None
    note: str = ""


@dataclass
class TickReport:
    at: str
    slot_id: str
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
            "slot_id": self.slot_id,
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


def _floor_qty(usd_amount: float, price: float) -> int:
    if price <= 0:
        return 0
    return max(0, int(math.floor(usd_amount / price)))


def run_slot_tick(
    broker: Broker,
    slot: SlotConfig,
    sheets: SheetsClientProtocol | None,
    rulebook: dict,
    *,
    dry_run: bool = False,
) -> TickReport:
    """단일 슬롯에 대해 1-tick 의사결정을 수행하고 Sheets에 기록."""

    ticker = slot.ticker
    split = slot.split
    one_unit_usd = slot.unit_usd
    actions: list[TickAction] = []

    # ── 브로커 조회 (권위적 소스) ──────────────────────────────────────────
    quote = broker.get_quote(ticker)
    pos = broker.get_position(ticker)

    avg = pos.avg_price if pos.avg_price and pos.avg_price > 0 else slot.avg_price
    qty = pos.qty if pos.qty and pos.qty > 0 else slot.qty
    progress = slot.progress_units / split if split else 0.0

    today_et = datetime.now(ET).strftime("%Y-%m-%d")
    is_new_trading_day = slot.last_et_date != today_et

    log.info("slot=%s cycle=%d progress=%.2f%% avg=%.4f qty=%s px=%.4f",
             slot.slot_id, slot.cycle_id, progress * 100, avg, qty, quote.price)

    vars_ctx = {
        "avg": avg if avg > 0 else quote.prev_close,
        "prev_close": quote.prev_close,
        "price": quote.price,
        "progress": progress,
    }

    # ── (1) 쿼터 손절 체크 ────────────────────────────────────────────────
    qcut = rulebook.get("quarter_cut") or {}
    if qcut and progress >= 1.0 and qty > 0:
        sell_qty = max(1, int(math.floor(qty * float(qcut["sell_ratio"]))))
        actions.append(TickAction("QUARTER_CUT", ticker, sell_qty, quote.price, "MARKET",
                                  f"progress≥100% quarter_cut#{slot.cycle_id}"))
        if not dry_run:
            broker.place_sell(ticker, sell_qty, None, "MARKET")

        avg_before = slot.avg_price
        if qcut.get("reset_cycle", True):
            slot.cycle_id += 1
            slot.progress_units = 0.0
            slot.last_et_date = today_et
            actions.append(TickAction("RESET", ticker, 0, None, None,
                                      f"new cycle {slot.cycle_id}"))

        if sheets and not dry_run:
            _save_slot(sheets, slot)
            _record_action(sheets, slot, actions[-2], avg_before, slot.avg_price,
                           progress, slot.progress_units / split)
        return _make_report(slot, quote, actions, one_unit_usd, progress)

    # ── (2) 기존 미체결 주문 취소 ─────────────────────────────────────────
    for ref in broker.get_pending(ticker):
        actions.append(TickAction("CANCEL", ticker, ref.qty, ref.price, ref.order_type,
                                  f"prev {ref.side} {ref.order_id}"))
        if not dry_run:
            try:
                broker.cancel(ref)
            except Exception as e:
                log.warning("cancel 실패: %s", e)

    # ── (3) 매수 주문 (큰수 + 작은수) ────────────────────────────────────
    db = rulebook["daily_buy"]
    big = db["big"]
    small = db["small"]

    big_price = evaluate(big["price_formula"], vars_ctx)
    small_price = evaluate(small["price_formula"], vars_ctx)
    big_qty = _floor_qty(one_unit_usd * float(big["size_ratio"]), big_price)
    small_qty = _floor_qty(one_unit_usd * float(small["size_ratio"]), small_price)

    prog_before = slot.progress_units / split

    if big_qty > 0:
        note = "buy_big" + ("" if is_new_trading_day else " (re-issue)")
        actions.append(TickAction("BUY", ticker, big_qty, big_price,
                                  big.get("order_type", "LOC"), note))
        if not dry_run:
            broker.place_buy(ticker, big_qty, big_price, big.get("order_type", "LOC"))
        if is_new_trading_day:
            slot.progress_units += float(big["size_ratio"])
    else:
        actions.append(TickAction("SKIP", ticker, 0, big_price, big.get("order_type", "LOC"),
                                  "buy_big qty=0"))

    if small_qty > 0:
        note = "buy_small" + ("" if is_new_trading_day else " (re-issue)")
        actions.append(TickAction("BUY", ticker, small_qty, small_price,
                                  small.get("order_type", "LOC"), note))
        if not dry_run:
            broker.place_buy(ticker, small_qty, small_price, small.get("order_type", "LOC"))
        if is_new_trading_day:
            slot.progress_units += float(small["size_ratio"])
    else:
        actions.append(TickAction("SKIP", ticker, 0, small_price, small.get("order_type", "LOC"),
                                  "buy_small qty=0"))

    slot.last_et_date = today_et
    prog_after = slot.progress_units / split

    # ── (4) 매도 분할 주문 ────────────────────────────────────────────────
    sell_rules = rulebook["sell"]
    threshold = float(sell_rules.get("half_threshold_progress", 0.5))
    legs = sell_rules["second_half" if progress > threshold else "first_half"]

    if qty > 0:
        for leg in legs:
            ratio = float(leg["ratio"])
            sell_qty = max(0, int(math.floor(qty * ratio)))
            if sell_qty == 0:
                continue
            sell_price = evaluate(leg["trigger_formula"], vars_ctx)
            leg_type = leg.get("order_type", "LIMIT_NEXT_DAY")
            actions.append(TickAction("SELL", ticker, sell_qty, sell_price, leg_type,
                                      f"{'후반' if progress > threshold else '전반'} sell"))
            if not dry_run:
                broker.place_sell(ticker, sell_qty, sell_price, leg_type)

    # ── (5) Sheets 갱신 ───────────────────────────────────────────────────
    if sheets and not dry_run:
        _save_slot(sheets, slot)
        # 매수 액션만 TradeRecord로 기록 (매도·취소는 별도 집계용)
        for act in actions:
            if act.kind in ("BUY", "SELL", "QUARTER_CUT"):
                _record_action(sheets, slot, act, avg, avg, prog_before, prog_after)

    return _make_report(slot, quote, actions, one_unit_usd, prog_after)


# ── 내부 헬퍼 ─────────────────────────────────────────────────────────────────

def _save_slot(sheets: SheetsClientProtocol, slot: SlotConfig) -> None:
    try:
        sheets.update_config(
            slot.slot_id,
            cycle_id=slot.cycle_id,
            progress_units=slot.progress_units,
            avg_price=slot.avg_price,
            qty=slot.qty,
            last_et_date=slot.last_et_date or "",
            status=slot.status,
        )
    except Exception as e:
        log.error("Sheets update_config 실패: %s", e)


def _record_action(
    sheets: SheetsClientProtocol,
    slot: SlotConfig,
    act: TickAction,
    avg_before: float,
    avg_after: float,
    prog_before: float,
    prog_after: float,
) -> None:
    side = "BUY" if act.kind in ("BUY", "QUARTER_CUT") else "SELL"
    if act.kind == "QUARTER_CUT":
        side = "SELL"
    record = TradeRecord(
        timestamp=datetime.now().isoformat(timespec="seconds"),
        slot_id=slot.slot_id,
        ticker=slot.ticker,
        cycle_id=slot.cycle_id,
        action=act.note.split(" ")[0] if act.note else act.kind.lower(),
        side=side,
        qty=act.qty,
        exec_price=act.price or 0.0,
        avg_before=avg_before,
        avg_after=avg_after,
        progress_before=prog_before,
        progress_after=prog_after,
        note=act.note,
    )
    try:
        sheets.append_trade_record(record)
    except Exception as e:
        log.error("Sheets append_trade_record 실패: %s", e)


def _make_report(slot: SlotConfig, quote, actions: list[TickAction],
                 one_unit_usd: float, progress: float) -> TickReport:
    return TickReport(
        at=datetime.now().isoformat(timespec="seconds"),
        slot_id=slot.slot_id,
        ticker=slot.ticker,
        cycle_id=slot.cycle_id,
        progress=progress,
        avg_price=slot.avg_price,
        qty=slot.qty,
        quote_price=quote.price,
        actions=actions,
        seed_usd=slot.seed_usd,
        one_unit_usd=one_unit_usd,
    )
