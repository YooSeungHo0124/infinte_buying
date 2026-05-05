"""HOME 페이지 — 전체 슬롯 요약."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from dashboard.components.price_feed import get_quote_yf


def render(configs: list):
    st.header("HOME — 활성 슬롯 요약")

    active = [c for c in configs if c.status == "active"]
    completed = [c for c in configs if c.status == "completed"]

    col1, col2, col3 = st.columns(3)
    col1.metric("활성 슬롯", len(active))
    col2.metric("완료 슬롯", len(completed))
    total_seed = sum(c.seed_usd for c in active)
    col3.metric("총 시드 (USD)", f"${total_seed:,.0f}")

    if not active:
        st.info("활성 슬롯이 없습니다. Google Sheets config 시트에 슬롯을 추가하세요.")
        return

    rows = []
    for c in active:
        try:
            q = get_quote_yf(c.ticker)
            cur_px = q["price"]
            pnl_pct = (cur_px - c.avg_price) / c.avg_price * 100 if c.avg_price > 0 else 0.0
        except Exception:
            cur_px = 0.0
            pnl_pct = 0.0

        rows.append({
            "슬롯 ID": c.slot_id,
            "종목": c.ticker,
            "사이클": c.cycle_id,
            "진행률 (%)": round(c.progress_pct, 1),
            "평단 ($)": round(c.avg_price, 4),
            "보유 수량": c.qty,
            "현재가 ($)": round(cur_px, 2),
            "수익률 (%)": round(pnl_pct, 2),
            "상태": c.status,
        })

    df = pd.DataFrame(rows)

    def _color_pnl(val):
        if val > 0:
            return "color: #00c851"
        elif val < 0:
            return "color: #ff4444"
        return ""

    styled = df.style.map(_color_pnl, subset=["수익률 (%)"])
    st.dataframe(styled, use_container_width=True, hide_index=True)
