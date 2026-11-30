"""Run from src/diffusion: streamlit run kr_report_web.py --server.address 127.0.0.1"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import kr_report_jobs as jobs
import kr_trace as trace

import pandas as pd
import streamlit as st

import kr_report_engine as eng

st.set_page_config(page_title='개미구조대', page_icon='📈', layout='wide')
PROJECT = Path(__file__).resolve().parent

from kr_product_web import PAGES, connection_page, data_settings, remember_inputs, render
import kr_product as product
remember_inputs()
if st.session_state.pop("product_go_home", False):
    st.session_state["app_page"] = "home"
if st.session_state.get("app_page") not in PAGES:
    st.session_state["app_page"] = "home"
with st.sidebar:
    st.title("개미구조대")
    page = st.radio("메뉴", list(PAGES), format_func=PAGES.get, key="app_page",
                    label_visibility="collapsed")
    st.divider()
    st.caption("원하는 작업만 실행할 수 있습니다.")
    st.caption("AI 로그인은 AI 연결 설정에서 관리하세요.")
from kr_report_collection import codex_status, claude_status


@st.cache_data(ttl=60, show_spinner=False)
def get_llm_status():
    return {'codex': codex_status(), 'claude': claude_status()}


def connected_agents():
    states = get_llm_status()
    st.session_state['product_connection_snapshot'] = states
    return [key for key in ('codex', 'claude') if states[key]['ready']]


def display_agent(key):
    return {'local': '데이터 기반 로컬 해설 (LLM 호출 없음)',
            'codex': 'Codex CLI (로그인 확인됨)',
            'claude': 'Claude CLI (로그인 확인됨)'}[key]



# Shared numerical settings; the strategy library is the single active formula.
for setting, default in (("shared_threads", 4), ("shared_fee", 20.), ("shared_fetch", True)):
    st.session_state[setting] = st.session_state.get(setting, default)
threads, fee, fetch = (st.session_state[x] for x in ("shared_threads", "shared_fee", "shared_fetch"))
if page in ("portfolio", "research"):
    with st.sidebar.expander("계산 설정"):
        threads = st.number_input("CPU 스레드", min_value=1, max_value=32, step=1, key="shared_threads")
        fetch = st.checkbox("원격 시세 자동 다운로드/갱신", key="shared_fetch")
        if page == "research":
            fee = st.number_input("편도 수수료 (bp)", min_value=0., max_value=500., step=1., key="shared_fee")
first = last = None
if page != "design":
    try:
        consensus = eng.load_consensus(PROJECT)
        last, first = consensus["date"].max(), consensus["date"].min()
        if pd.isna(first) or pd.isna(last):
            raise ValueError("유효 컨센서스 날짜 없음")
    except Exception:
        first = last = None
if page == "connection":
    connection_page(PROJECT,get_llm_status)
    active=st.session_state.setdefault("product_active",dict(product.DEFAULT))
    rows,_=product.list_versions(PROJECT)
    if active["id"] not in {x["id"] for x in rows}:
        product.activate(st.session_state,dict(product.DEFAULT))
        active=st.session_state["product_active"]
    data_settings(PROJECT,active,last.date() if last is not None else None,eng,connected_agents,display_agent,get_llm_status,
                  dict(K=eng.FIXED_K,seed=eng.FIXED_SEED,threads=int(threads),fetch=bool(fetch)))
    st.stop()
render(PROJECT, first.date() if first is not None else None, last.date() if last is not None else None,
       eng, jobs, connected_agents, display_agent, threads=threads, fee=fee, fetch=fetch,
       page=page, get_llm_status=get_llm_status)
