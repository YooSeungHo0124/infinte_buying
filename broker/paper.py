"""오프라인 페이퍼 브로커 — KIS 키 없이 엔진 로직만 검증할 때 사용.

상태는 Infinity/state/paper_book.json에 저장.
"""

from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from .kis import OrderRef, Position, Quote

BOOK_PATH = Path(__file__).resolve().parents[1] / "state" / "paper_book.json"


class PaperBroker:
    def __init__(self, ticker: str = "TQQQ", starting_cash: float = 10_000.0):
        self.ticker = ticker
        self.book = self._load(starting_cash)

    def _load(self, starting_cash: float) -> dict:
        if BOOK_PATH.exists():
            return json.loads(BOOK_PATH.read_text(encoding="utf-8"))
        b = {
            "cash": starting_cash,
            "positions": {},  # ticker -> {qty, avg}
            "orders": [],     # OrderRef-like
            "next_order_id": 1,
            "last_quote": {}, # ticker -> {price, prev_close}
        }
        self._save(b)
        return b

    def _save(self, b: dict | None = None) -> None:
        BOOK_PATH.parent.mkdir(parents=True, exist_ok=True)
        BOOK_PATH.write_text(json.dumps(b or self.book, ensure_ascii=False, indent=2), encoding="utf-8")

    # ── feed: 외부에서 가격을 주입(또는 무작위 워킹 시뮬용) ──
    def set_quote(self, ticker: str, price: float, prev_close: float | None = None) -> None:
        self.book["last_quote"][ticker] = {
            "price": float(price),
            "prev_close": float(prev_close if prev_close is not None else price),
        }
        self._save()

    # ── 인터페이스 ──
    def get_quote(self, ticker: str) -> Quote:
        q = self.book["last_quote"].get(ticker, {"price": 100.0, "prev_close": 100.0})
        return Quote(ticker=ticker, price=q["price"], prev_close=q["prev_close"])

    def get_cash(self) -> float:
        return float(self.book["cash"])

    def get_position(self, ticker: str) -> Position:
        p = self.book["positions"].get(ticker, {"qty": 0.0, "avg": 0.0})
        return Position(ticker=ticker, qty=p["qty"], avg_price=p["avg"], market_value=p["qty"] * p["avg"])

    def _new_id(self) -> str:
        oid = str(self.book["next_order_id"])
        self.book["next_order_id"] += 1
        return oid

    def place_buy(self, ticker, qty, price, order_type="LIMIT") -> OrderRef:
        oid = self._new_id()
        self.book["orders"].append({
            "order_id": oid, "ticker": ticker, "side": "BUY",
            "qty": int(qty), "price": float(price or 0), "order_type": order_type,
        })
        self._save()
        return OrderRef(order_id=oid, ticker=ticker, side="BUY",
                        qty=qty, price=price or 0.0, order_type=order_type)

    def place_sell(self, ticker, qty, price, order_type="LIMIT") -> OrderRef:
        oid = self._new_id()
        self.book["orders"].append({
            "order_id": oid, "ticker": ticker, "side": "SELL",
            "qty": int(qty), "price": float(price or 0), "order_type": order_type,
        })
        self._save()
        return OrderRef(order_id=oid, ticker=ticker, side="SELL",
                        qty=qty, price=price or 0.0, order_type=order_type)

    def get_pending(self, ticker: str | None = None) -> list[OrderRef]:
        out = []
        for o in self.book["orders"]:
            if ticker and o["ticker"] != ticker:
                continue
            out.append(OrderRef(**{k: o[k] for k in
                                   ("order_id", "ticker", "side", "qty", "price", "order_type")}))
        return out

    def cancel(self, ref: OrderRef) -> None:
        self.book["orders"] = [o for o in self.book["orders"] if o["order_id"] != ref.order_id]
        self._save()

    # ── 시뮬: LOC 종가 기준 체결 처리 ──
    def settle_loc(self, ticker: str, close_price: float) -> list[dict]:
        """LOC 주문을 종가 기준으로 체결 처리. 체결 내역 반환."""
        filled = []
        remaining = []
        for o in self.book["orders"]:
            if o["ticker"] != ticker or o["order_type"] != "LOC":
                remaining.append(o)
                continue
            if o["side"] == "BUY" and close_price <= o["price"]:
                self._fill_buy(ticker, o["qty"], close_price)
                filled.append({**o, "fill_price": close_price})
            elif o["side"] == "SELL" and close_price >= o["price"]:
                self._fill_sell(ticker, o["qty"], close_price)
                filled.append({**o, "fill_price": close_price})
            else:
                remaining.append(o)
        self.book["orders"] = remaining
        self._save()
        return filled

    def _fill_buy(self, ticker, qty, px):
        pos = self.book["positions"].setdefault(ticker, {"qty": 0.0, "avg": 0.0})
        new_qty = pos["qty"] + qty
        pos["avg"] = (pos["qty"] * pos["avg"] + qty * px) / new_qty if new_qty else 0.0
        pos["qty"] = new_qty
        self.book["cash"] -= qty * px

    def _fill_sell(self, ticker, qty, px):
        pos = self.book["positions"].setdefault(ticker, {"qty": 0.0, "avg": 0.0})
        sell_qty = min(qty, pos["qty"])
        pos["qty"] -= sell_qty
        if pos["qty"] <= 0:
            pos["qty"] = 0.0
            pos["avg"] = 0.0
        self.book["cash"] += sell_qty * px
