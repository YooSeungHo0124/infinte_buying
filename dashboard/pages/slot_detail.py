"""슬롯 상세 페이지 — LOC 주문 가이드 + 거래이력 + 수익률 차트."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from dashboard.components.price_feed import get_quote_yf
from engine.formula import evaluate


def render(configs: list, sheets_client):
    st.header("슬롯 상세")

    active_slots = [c for c in configs if c.status in ("active", "paused")]
    if not active_slots:
        st.info("활성 슬롯이 없습니다.")
        return

    import json
    rulebook_path = Path(__file__).resolve().parents[2] / "config" / "rulebook.json"
    rulebook = json.loads(rulebook_path.read_text(encoding="utf-8"))

    slot_ids = [c.slot_id for c in active_slots]
    selected_id = st.selectbox("슬롯 선택", slot_ids)
    slot = next(c for c in active_slots if c.slot_id == selected_id)

    # ── 슬롯 기본 정보 ────────────────────────────────────────────────────
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("사이클", slot.cycle_id)
    col2.metric("진행률", f"{slot.progress_pct:.1f}%")
    col3.metric("평단 ($)", f"{slot.avg_price:.4f}")
    col4.metric("보유 수량", slot.qty)

    st.divider()

    # ── LOC 주문 가이드 ───────────────────────────────────────────────────
    st.subheader("LOC 주문 가이드")
    st.caption("아래 가격은 yfinance 기준입니다. KIS에서 직접 주문하세요.")

    with st.spinner("가격 조회 중..."):
        try:
            q = get_quote_yf(slot.ticker)
            cur_px = q["price"]
            prev_close = q["prev_close"]
        except Exception as e:
            st.error(f"가격 조회 실패: {e}")
            cur_px = slot.avg_price or 0
            prev_close = cur_px

    split = slot.split
    one_unit_usd = slot.unit_usd
    avg = slot.avg_price if slot.avg_price > 0 else prev_close
    progress = slot.progress_units / split if split else 0.0

    vars_ctx = {
        "avg": avg,
        "prev_close": prev_close,
        "price": cur_px,
        "progress": progress,
    }

    db = rulebook["daily_buy"]
    big = db["big"]
    small = db["small"]

    try:
        big_price = evaluate(big["price_formula"], vars_ctx)
        small_price = evaluate(small["price_formula"], vars_ctx)
        big_qty = max(0, int(one_unit_usd * float(big["size_ratio"]) / big_price)) if big_price > 0 else 0
        small_qty = max(0, int(one_unit_usd * float(small["size_ratio"]) / small_price)) if small_price > 0 else 0

        col_big, col_small = st.columns(2)
        with col_big:
            st.markdown(
                f"""<div style="background:#1a3a1a;padding:16px;border-radius:8px;border:1px solid #00c851">
                <h4 style="color:#00c851;margin:0">📈 큰수 LOC 매수</h4>
                <p style="font-size:1.4em;margin:8px 0"><b>{big_qty}주 @ ${big_price:.2f}</b></p>
                <small style="color:#aaa">≈ ${big_qty * big_price:,.0f} USD</small>
                </div>""",
                unsafe_allow_html=True,
            )
        with col_small:
            st.markdown(
                f"""<div style="background:#1a1a3a;padding:16px;border-radius:8px;border:1px solid #4488ff">
                <h4 style="color:#4488ff;margin:0">📉 작은수 LOC 매수</h4>
                <p style="font-size:1.4em;margin:8px 0"><b>{small_qty}주 @ ${small_price:.2f}</b></p>
                <small style="color:#aaa">≈ ${small_qty * small_price:,.0f} USD</small>
                </div>""",
                unsafe_allow_html=True,
            )
    except Exception as e:
        st.error(f"공식 계산 실패: {e}")

    # 현재가 + 환율 표시
    st.caption(f"현재가: ${cur_px:.2f} | 전일종가: ${prev_close:.2f} | "
               f"USD/KRW: {q.get('usd_krw', 0):,.0f}")

    st.divider()

    # ── 거래이력 ──────────────────────────────────────────────────────────
    st.subheader("거래이력 (최근 50건)")
    try:
        history = sheets_client.fetch_slot_history(slot.slot_id, limit=50)
        if history:
            hist_rows = [
                {
                    "시간": r.timestamp,
                    "액션": r.action,
                    "방향": r.side,
                    "수량": r.qty,
                    "체결가 ($)": r.exec_price,
                    "평단 이전 ($)": round(r.avg_before, 4),
                    "평단 이후 ($)": round(r.avg_after, 4),
                    "진행률 이후": f"{r.progress_after:.1%}",
                    "메모": r.note,
                }
                for r in reversed(history)
            ]
            st.dataframe(pd.DataFrame(hist_rows), use_container_width=True, hide_index=True)
        else:
            st.info("거래이력이 없습니다.")
    except Exception as e:
        st.error(f"거래이력 조회 실패: {e}")

    # ── 수익률 차트 ───────────────────────────────────────────────────────
    st.subheader("평단 추이")
    try:
        history = sheets_client.fetch_slot_history(slot.slot_id, limit=200)
        buy_hist = [r for r in history if r.side == "BUY" and r.avg_after > 0]
        if len(buy_hist) >= 2:
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=[r.timestamp for r in buy_hist],
                y=[r.avg_after for r in buy_hist],
                mode="lines+markers",
                name="평단",
                line=dict(color="#4488ff"),
            ))
            fig.update_layout(
                height=300,
                margin=dict(l=0, r=0, t=20, b=0),
                yaxis_title="평단 ($)",
                xaxis_title="",
            )
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info("차트 표시에 충분한 데이터가 없습니다.")
    except Exception as e:
        st.error(f"차트 렌더링 실패: {e}")
