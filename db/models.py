"""슬롯 상태 및 거래 기록 데이터 모델."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class SlotConfig:
    slot_id: str                        # e.g. "TQQQ-1"
    ticker: str                         # e.g. "TQQQ"
    seed_usd: float                     # 총 시드 USD
    split: int                          # 분할 수 (기본 40)
    status: Literal["active", "completed", "paused"] = "active"
    cycle_id: int = 1
    progress_units: float = 0.0         # 누적 회차 수 (e.g. 12.5)
    avg_price: float = 0.0
    qty: float = 0.0
    last_et_date: str | None = None     # 마지막 주문 처리한 ET 날짜 (YYYY-MM-DD)
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    notes: str = ""

    @property
    def progress_pct(self) -> float:
        return self.progress_units / self.split * 100 if self.split else 0.0

    @property
    def unit_usd(self) -> float:
        return self.seed_usd / self.split if self.split else 0.0

    def to_row(self) -> list:
        return [
            self.slot_id, self.ticker, self.seed_usd, self.split,
            self.status, self.cycle_id, self.progress_units,
            self.avg_price, self.qty, self.last_et_date or "",
            self.started_at, self.notes,
        ]

    @classmethod
    def from_row(cls, row: list) -> SlotConfig:
        def _f(v, default=0.0):
            try:
                return float(v) if v not in (None, "") else default
            except (ValueError, TypeError):
                return default

        def _i(v, default=1):
            try:
                return int(v) if v not in (None, "") else default
            except (ValueError, TypeError):
                return default

        return cls(
            slot_id=str(row[0]),
            ticker=str(row[1]),
            seed_usd=_f(row[2]),
            split=_i(row[3]),
            status=str(row[4]) if row[4] else "active",
            cycle_id=_i(row[5]),
            progress_units=_f(row[6]),
            avg_price=_f(row[7]),
            qty=_f(row[8]),
            last_et_date=str(row[9]) if row[9] else None,
            started_at=str(row[10]) if row[10] else datetime.now().isoformat(timespec="seconds"),
            notes=str(row[11]) if len(row) > 11 else "",
        )


@dataclass
class TradeRecord:
    timestamp: str
    slot_id: str
    ticker: str
    cycle_id: int
    action: str                         # "buy_big", "buy_small", "sell", "quarter_cut"
    side: Literal["BUY", "SELL"]
    qty: float
    exec_price: float
    avg_before: float
    avg_after: float
    progress_before: float
    progress_after: float
    note: str = ""

    def to_row(self) -> list:
        return [
            self.timestamp, self.slot_id, self.ticker, self.cycle_id,
            self.action, self.side, self.qty, self.exec_price,
            self.avg_before, self.avg_after,
            self.progress_before, self.progress_after,
            self.note,
        ]

    @classmethod
    def from_row(cls, row: list) -> TradeRecord:
        def _f(v):
            try:
                return float(v) if v not in (None, "") else 0.0
            except (ValueError, TypeError):
                return 0.0

        return cls(
            timestamp=str(row[0]),
            slot_id=str(row[1]),
            ticker=str(row[2]),
            cycle_id=int(row[3]) if row[3] else 1,
            action=str(row[4]),
            side=str(row[5]),
            qty=_f(row[6]),
            exec_price=_f(row[7]),
            avg_before=_f(row[8]),
            avg_after=_f(row[9]),
            progress_before=_f(row[10]),
            progress_after=_f(row[11]),
            note=str(row[12]) if len(row) > 12 else "",
        )
