"""한국투자증권 KIS API 래퍼 (python-kis 기반)

엔진이 의존하는 메서드만 노출:
    - get_quote(ticker) -> Quote
    - get_position(ticker) -> Position (qty, avg_price, market_value)
    - get_cash() -> float (USD 가능 잔액)
    - place_buy(ticker, qty, price, order_type) -> OrderRef
    - place_sell(ticker, qty, price, order_type) -> OrderRef
    - get_pending(ticker=None) -> list[OrderRef]
    - cancel(order_ref)

order_type:
    LOC                : 미국 장마감 지정가 (Limit On Close)
    LIMIT              : 일반 지정가
    LIMIT_NEXT_DAY     : 다음 영업일 지정가 (현재는 LIMIT으로 폴백)
    MARKET             : 시장가
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal

from .credentials import KisCreds, load_credentials

log = logging.getLogger("infinity.broker")

OrderType = Literal["LOC", "LIMIT", "LIMIT_NEXT_DAY", "MARKET"]


@dataclass
class Quote:
    ticker: str
    price: float          # 현재가 (USD)
    prev_close: float     # 전일종가 (USD)
    currency: str = "USD"


@dataclass
class Position:
    ticker: str
    qty: float
    avg_price: float
    market_value: float


@dataclass
class OrderRef:
    order_id: str
    ticker: str
    side: Literal["BUY", "SELL"]
    qty: float
    price: float
    order_type: OrderType
    raw: Any = None  # python-kis 원본 객체 보관


class KisBroker:
    """python-kis 위에 무한매수법 엔진이 사용하는 좁은 인터페이스를 제공."""

    def __init__(self, creds: KisCreds | None = None):
        self.creds = creds or load_credentials()
        self._kis = self._build_pykis()

    # ──────────────────── 인증 ────────────────────
    def _build_pykis(self):
        # lazy import: 라이브러리 미설치 환경에서도 모듈 import 자체는 가능
        try:
            from pykis import PyKis  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError(
                "python-kis 미설치. `pip install python-kis` 실행 필요"
            ) from e

        c = self.creds
        if c.env == "real":
            return PyKis(
                id=c.hts_id,
                account=c.account,
                appkey=c.appkey,
                secretkey=c.secretkey,
                keep_token=True,
            )
        # 모의투자: 실계좌 인증 + 모의계좌 키 동시 전달
        return PyKis(
            id=c.hts_id,
            account=c.account,
            appkey=c.appkey,
            secretkey=c.secretkey,
            virtual_id=c.hts_id,
            virtual_appkey=c.virtual_appkey,
            virtual_secretkey=c.virtual_secretkey,
            keep_token=True,
        )

    # ──────────────────── 시세 ────────────────────
    def get_quote(self, ticker: str) -> Quote:
        stock = self._kis.stock(ticker)
        q = stock.quote()
        # python-kis Quote 객체에서 필드 추출 (라이브러리 버전 차이에 약간 방어적)
        price = float(getattr(q, "close", None) or getattr(q, "price", 0.0))
        prev = float(getattr(q, "prev_close", None) or getattr(q, "prev_price", price))
        return Quote(ticker=ticker, price=price, prev_close=prev)

    # ──────────────────── 잔고/포지션 ────────────────────
    def _balance(self):
        return self._kis.account().balance()

    def get_cash(self) -> float:
        bal = self._balance()
        # 외화(USD) 가용 잔액 우선, 없으면 KRW 환산 가용
        usd = getattr(bal, "deposit_usd", None) or getattr(bal, "foreign_cash_usd", None)
        if usd is not None:
            return float(usd)
        return float(getattr(bal, "deposit", 0.0))

    def get_position(self, ticker: str) -> Position:
        bal = self._balance()
        for s in getattr(bal, "stocks", []) or []:
            sym = getattr(s, "symbol", None) or getattr(s, "ticker", None)
            if sym and sym.upper() == ticker.upper():
                qty = float(getattr(s, "qty", 0))
                avg = float(getattr(s, "avg_price", 0) or getattr(s, "purchase_price", 0))
                mv = float(getattr(s, "market_value", qty * avg))
                return Position(ticker=ticker, qty=qty, avg_price=avg, market_value=mv)
        return Position(ticker=ticker, qty=0.0, avg_price=0.0, market_value=0.0)

    # ──────────────────── 주문 ────────────────────
    def place_buy(self, ticker: str, qty: int, price: float | None,
                  order_type: OrderType = "LIMIT") -> OrderRef:
        stock = self._kis.stock(ticker)
        log.info(f"BUY {ticker} qty={qty} px={price} type={order_type}")
        if order_type == "MARKET" or price is None:
            order = stock.buy(qty=qty)
        else:
            order = stock.buy(price=float(price), qty=int(qty))
        return self._wrap(order, ticker, "BUY", qty, price or 0.0, order_type)

    def place_sell(self, ticker: str, qty: int, price: float | None,
                   order_type: OrderType = "LIMIT") -> OrderRef:
        stock = self._kis.stock(ticker)
        log.info(f"SELL {ticker} qty={qty} px={price} type={order_type}")
        if order_type == "MARKET" or price is None:
            order = stock.sell(qty=qty)
        else:
            order = stock.sell(price=float(price), qty=int(qty))
        return self._wrap(order, ticker, "SELL", qty, price or 0.0, order_type)

    def _wrap(self, order, ticker, side, qty, price, ot) -> OrderRef:
        oid = str(getattr(order, "order_no", None) or getattr(order, "order_id", "")) or "?"
        return OrderRef(order_id=oid, ticker=ticker, side=side,
                        qty=float(qty), price=float(price), order_type=ot, raw=order)

    # ──────────────────── 미체결/취소 ────────────────────
    def get_pending(self, ticker: str | None = None) -> list[OrderRef]:
        out: list[OrderRef] = []
        for o in self._kis.account().pending_orders():
            sym = getattr(o, "symbol", None) or getattr(o, "ticker", "")
            if ticker and sym and sym.upper() != ticker.upper():
                continue
            side = "BUY" if str(getattr(o, "side", "")).upper().startswith("B") else "SELL"
            qty = float(getattr(o, "qty", 0))
            px = float(getattr(o, "price", 0))
            oid = str(getattr(o, "order_no", None) or getattr(o, "order_id", ""))
            out.append(OrderRef(order_id=oid, ticker=sym, side=side,
                                qty=qty, price=px, order_type="LIMIT", raw=o))
        return out

    def cancel(self, ref: OrderRef) -> None:
        if ref.raw is not None and hasattr(ref.raw, "cancel"):
            log.info(f"CANCEL {ref.ticker} {ref.side} {ref.order_id}")
            ref.raw.cancel()
        else:
            log.warning(f"cancel: raw 객체 없음 / order_id={ref.order_id}")
