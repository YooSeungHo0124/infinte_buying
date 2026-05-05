"""Yahoo Finance 가격 피드 (대시보드 표시용)."""

from __future__ import annotations

import logging
from functools import lru_cache

log = logging.getLogger(__name__)

_USD_KRW_TICKERS = ["KRW=X", "USDKRW=X"]


@lru_cache(maxsize=32)
def get_quote_yf(ticker: str) -> dict:
    """yfinance로 현재가, 전일종가, USD/KRW 환율 조회.

    Returns:
        {"price": float, "prev_close": float, "usd_krw": float, "ticker": str}
    """
    try:
        import yfinance as yf
        t = yf.Ticker(ticker)
        info = t.fast_info
        price = float(info.last_price or 0)
        prev_close = float(info.previous_close or 0)
    except Exception as e:
        log.warning("yfinance 조회 실패 (%s): %s", ticker, e)
        price = 0.0
        prev_close = 0.0

    usd_krw = _get_usd_krw()
    return {"ticker": ticker, "price": price, "prev_close": prev_close, "usd_krw": usd_krw}


def _get_usd_krw() -> float:
    try:
        import yfinance as yf
        for sym in _USD_KRW_TICKERS:
            try:
                info = yf.Ticker(sym).fast_info
                rate = float(info.last_price or 0)
                if rate > 100:
                    return rate
            except Exception:
                continue
    except Exception as e:
        log.warning("USD/KRW 조회 실패: %s", e)
    return 0.0
