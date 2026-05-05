"""Infinity 대시보드 — 메인 앱.

실행:
    streamlit run dashboard/app.py

Streamlit Cloud 배포 시 secrets.toml:
    GSHEET_ID = "스프레드시트 ID"
    [GOOGLE_SERVICE_ACCOUNT]
    type = "service_account"
    ...
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

st.set_page_config(
    page_title="Infinity Dashboard",
    page_icon="♾️",
    layout="wide",
    initial_sidebar_state="expanded",
)


@st.cache_resource(ttl=30)
def _get_sheets_client():
    gsheet_id = st.secrets.get("GSHEET_ID", "")
    sa = st.secrets.get("GOOGLE_SERVICE_ACCOUNT", {})
    if not gsheet_id or not sa:
        return None
    from db.sheets_client import SheetsClient
    return SheetsClient(spreadsheet_id=gsheet_id, service_account_json=dict(sa))


@st.cache_data(ttl=60)
def _load_configs(_sheets):
    if _sheets is None:
        return []
    return _sheets.fetch_all_configs()


def main():
    sheets = _get_sheets_client()

    with st.sidebar:
        st.title("♾️ Infinity")
        st.caption("라오어 무한매수법 대시보드")
        st.divider()
        page = st.radio(
            "페이지",
            ["🏠 HOME", "📊 슬롯 상세", "✅ 완료 아카이브"],
            label_visibility="collapsed",
        )
        st.divider()
        if st.button("🔄 새로고침"):
            st.cache_data.clear()
            st.rerun()

        if sheets is None:
            st.warning("Sheets 미연결\n\nsecrets.toml 확인")

    configs = _load_configs(sheets)

    if page == "🏠 HOME":
        from dashboard.pages.home import render
        render(configs)

    elif page == "📊 슬롯 상세":
        from dashboard.pages.slot_detail import render
        if sheets is None:
            st.error("Google Sheets 연결이 필요합니다.")
        else:
            render(configs, sheets)

    elif page == "✅ 완료 아카이브":
        from dashboard.pages.archive import render
        if sheets is None:
            st.error("Google Sheets 연결이 필요합니다.")
        else:
            render(configs, sheets)


if __name__ == "__main__":
    main()
