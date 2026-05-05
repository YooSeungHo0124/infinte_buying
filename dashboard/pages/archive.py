"""완료 아카이브 페이지 — 완료된 슬롯 사이클 요약."""

from __future__ import annotations

import pandas as pd
import streamlit as st


def render(configs: list, sheets_client):
    st.header("완료 아카이브")

    completed = [c for c in configs if c.status == "completed"]
    if not completed:
        st.info("완료된 슬롯이 없습니다.")
        return

    rows = []
    for c in completed:
        # 거래이력에서 사이클 기간 + 수익률 집계
        try:
            history = sheets_client.fetch_slot_history(c.slot_id, limit=500)
        except Exception:
            history = []

        sells = [r for r in history if r.side == "SELL" and r.exec_price > 0]
        buys = [r for r in history if r.side == "BUY" and r.exec_price > 0]

        avg_buy = (sum(r.exec_price * r.qty for r in buys) / sum(r.qty for r in buys)
                   if buys else 0)
        avg_sell = (sum(r.exec_price * r.qty for r in sells) / sum(r.qty for r in sells)
                    if sells else 0)
        pnl_pct = (avg_sell - avg_buy) / avg_buy * 100 if avg_buy > 0 else 0.0

        started = c.started_at[:10] if c.started_at else "-"

        rows.append({
            "슬롯 ID": c.slot_id,
            "종목": c.ticker,
            "시작일": started,
            "시드 ($)": c.seed_usd,
            "사이클": c.cycle_id,
            "평균 매수가 ($)": round(avg_buy, 4),
            "평균 매도가 ($)": round(avg_sell, 4),
            "수익률 (%)": round(pnl_pct, 2),
            "총 매수 건수": len(buys),
            "총 매도 건수": len(sells),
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

    # 수익률 바 차트
    if len(rows) > 0:
        st.subheader("슬롯별 수익률")
        import plotly.graph_objects as go
        fig = go.Figure(go.Bar(
            x=[r["슬롯 ID"] for r in rows],
            y=[r["수익률 (%)"] for r in rows],
            marker_color=["#00c851" if r["수익률 (%)"] >= 0 else "#ff4444" for r in rows],
        ))
        fig.update_layout(height=300, margin=dict(l=0, r=0, t=20, b=0),
                          yaxis_title="수익률 (%)")
        st.plotly_chart(fig, use_container_width=True)
