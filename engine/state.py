"""사이클/회차 상태 영속화."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

STATE_PATH = Path(__file__).resolve().parents[1] / "state" / "state.json"


@dataclass
class CycleState:
    cycle_id: int = 1
    started_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    progress_units: float = 0.0          # 누적 회차 수 (예: 12.5)
    avg_price: float = 0.0
    qty: float = 0.0
    invested_usd: float = 0.0
    last_tick_at: str | None = None
    last_order_et_date: str | None = None   # 회차 진행은 ET 영업일 1회만
    notes: list[str] = field(default_factory=list)
    quarter_cuts: int = 0


def load_state() -> CycleState:
    if not STATE_PATH.exists():
        return CycleState()
    raw = json.loads(STATE_PATH.read_text(encoding="utf-8"))
    return CycleState(**raw)


def save_state(s: CycleState) -> None:
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    STATE_PATH.write_text(json.dumps(asdict(s), ensure_ascii=False, indent=2), encoding="utf-8")


def reset_cycle(s: CycleState, *, keep_position: bool, reason: str) -> CycleState:
    new = CycleState(
        cycle_id=s.cycle_id + 1,
        started_at=datetime.now().isoformat(timespec="seconds"),
        progress_units=0.0,
        avg_price=s.avg_price if keep_position else 0.0,
        qty=s.qty if keep_position else 0.0,
        invested_usd=s.invested_usd if keep_position else 0.0,
        quarter_cuts=s.quarter_cuts,
        notes=[f"reset: {reason}"],
    )
    save_state(new)
    return new
