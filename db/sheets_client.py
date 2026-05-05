"""Google Sheets DB 클라이언트.

config 시트: 슬롯 상태 (SlotConfig 1행 = 1슬롯)
history 시트: 거래 기록 (TradeRecord 추가 전용)

사용 예:
    from db.sheets_client import SheetsClient
    client = SheetsClient(spreadsheet_id="...", service_account_json={...})
    configs = client.fetch_all_configs()
"""

from __future__ import annotations

import json
import logging
from typing import Any

import gspread
from google.oauth2.service_account import Credentials

from db.models import SlotConfig, TradeRecord

logger = logging.getLogger(__name__)

CONFIG_SHEET = "config"
HISTORY_SHEET = "history"

CONFIG_HEADERS = [
    "slot_id", "ticker", "seed_usd", "split", "status", "cycle_id",
    "progress_units", "avg_price", "qty", "last_et_date", "started_at", "notes",
]
HISTORY_HEADERS = [
    "timestamp", "slot_id", "ticker", "cycle_id", "action", "side",
    "qty", "exec_price", "avg_before", "avg_after",
    "progress_before", "progress_after", "note",
]

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive.file",
]


class SheetsClient:
    def __init__(self, spreadsheet_id: str, service_account_json: dict | str):
        if isinstance(service_account_json, str):
            service_account_json = json.loads(service_account_json)
        creds = Credentials.from_service_account_info(service_account_json, scopes=SCOPES)
        self._gc = gspread.authorize(creds)
        self._spreadsheet_id = spreadsheet_id
        self._sh = self._gc.open_by_key(spreadsheet_id)

    def _get_ws(self, name: str) -> gspread.Worksheet:
        try:
            return self._sh.worksheet(name)
        except gspread.WorksheetNotFound:
            ws = self._sh.add_worksheet(title=name, rows=1000, cols=20)
            if name == CONFIG_SHEET:
                ws.append_row(CONFIG_HEADERS)
            elif name == HISTORY_SHEET:
                ws.append_row(HISTORY_HEADERS)
            return ws

    # ── 조회 ──────────────────────────────────────────────────────────────────

    def fetch_all_configs(self) -> list[SlotConfig]:
        ws = self._get_ws(CONFIG_SHEET)
        rows = ws.get_all_values()
        if not rows or rows[0] != CONFIG_HEADERS:
            return []
        results = []
        for row in rows[1:]:
            if not row or not row[0]:
                continue
            try:
                results.append(SlotConfig.from_row(row))
            except Exception as e:
                logger.warning("SlotConfig 파싱 실패 (row=%s): %s", row, e)
        return results

    def fetch_slot_history(self, slot_id: str, limit: int = 100) -> list[TradeRecord]:
        ws = self._get_ws(HISTORY_SHEET)
        rows = ws.get_all_values()
        if not rows or rows[0] != HISTORY_HEADERS:
            return []
        matches = [r for r in rows[1:] if r and len(r) > 1 and r[1] == slot_id]
        records = []
        for row in matches[-limit:]:
            try:
                records.append(TradeRecord.from_row(row))
            except Exception as e:
                logger.warning("TradeRecord 파싱 실패 (row=%s): %s", row, e)
        return records

    # ── 갱신 ──────────────────────────────────────────────────────────────────

    def update_config(self, slot_id: str, **updates: Any) -> None:
        """config 시트에서 slot_id 행을 찾아 지정 컬럼만 갱신."""
        ws = self._get_ws(CONFIG_SHEET)
        header_row = ws.row_values(1)
        col_index = {h: i + 1 for i, h in enumerate(header_row)}  # 1-based

        # slot_id 행 찾기
        cell = ws.find(slot_id, in_column=col_index.get("slot_id", 1))
        if cell is None:
            raise KeyError(f"slot_id '{slot_id}' not found in config sheet")

        row_num = cell.row
        for key, value in updates.items():
            if key not in col_index:
                logger.warning("컬럼 '%s' 없음 — 건너뜀", key)
                continue
            ws.update_cell(row_num, col_index[key], value if value is not None else "")

    def upsert_config(self, slot: SlotConfig) -> None:
        """slot_id 있으면 전체 행 갱신, 없으면 신규 추가."""
        ws = self._get_ws(CONFIG_SHEET)
        cell = ws.find(slot.slot_id, in_column=1)
        if cell is not None:
            row_range = f"A{cell.row}:{chr(ord('A') + len(CONFIG_HEADERS) - 1)}{cell.row}"
            ws.update(row_range, [slot.to_row()])
        else:
            ws.append_row(slot.to_row())

    # ── 기록 추가 ─────────────────────────────────────────────────────────────

    def append_trade_record(self, record: TradeRecord) -> None:
        ws = self._get_ws(HISTORY_SHEET)
        ws.append_row(record.to_row())

    # ── 유틸 ──────────────────────────────────────────────────────────────────

    def ensure_headers(self) -> None:
        """시트 헤더가 없으면 생성. 초기 설정용."""
        for name, headers in [(CONFIG_SHEET, CONFIG_HEADERS), (HISTORY_SHEET, HISTORY_HEADERS)]:
            ws = self._get_ws(name)
            first = ws.row_values(1)
            if not first:
                ws.append_row(headers)


# ── 스모크 테스트 ──────────────────────────────────────────────────────────────

def _smoke_test():
    import os
    from datetime import datetime

    spreadsheet_id = os.environ.get("GSHEET_ID")
    sa_json = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")

    if not spreadsheet_id or not sa_json:
        print("환경변수 GSHEET_ID, GOOGLE_SERVICE_ACCOUNT_JSON 필요")
        return

    client = SheetsClient(spreadsheet_id, sa_json)

    # 헤더 보장
    client.ensure_headers()

    # 테스트 슬롯 upsert
    test_slot = SlotConfig(
        slot_id="SMOKE-TEST",
        ticker="TQQQ",
        seed_usd=5000.0,
        split=40,
        status="paused",
        notes="smoke test",
    )
    client.upsert_config(test_slot)
    print("✓ upsert_config")

    # 조회
    configs = client.fetch_all_configs()
    found = next((c for c in configs if c.slot_id == "SMOKE-TEST"), None)
    assert found is not None, "SMOKE-TEST 슬롯 조회 실패"
    assert found.seed_usd == 5000.0
    print(f"✓ fetch_all_configs ({len(configs)}개 슬롯)")

    # 부분 갱신
    client.update_config("SMOKE-TEST", avg_price=55.5, progress_units=2.5)
    print("✓ update_config")

    # 거래 기록 추가
    record = TradeRecord(
        timestamp=datetime.now().isoformat(timespec="seconds"),
        slot_id="SMOKE-TEST",
        ticker="TQQQ",
        cycle_id=1,
        action="buy_big",
        side="BUY",
        qty=1.0,
        exec_price=55.0,
        avg_before=0.0,
        avg_after=55.0,
        progress_before=0.0,
        progress_after=0.5,
        note="smoke test record",
    )
    client.append_trade_record(record)
    print("✓ append_trade_record")

    # 히스토리 조회
    history = client.fetch_slot_history("SMOKE-TEST")
    assert len(history) >= 1
    print(f"✓ fetch_slot_history ({len(history)}건)")

    print("\n✅ 스모크 테스트 통과")


if __name__ == "__main__":
    _smoke_test()
