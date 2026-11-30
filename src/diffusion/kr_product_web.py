"""Product home; all heavy operations are explicit independent button actions."""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

import pandas as pd
import streamlit as st

import kr_product as product
import kr_formula_agent as agent
import kr_formula_diag as diag
from kr_formula_survey import QUESTIONS, check_expectations


def _label(item):
    return f"{item['name']} · v{item['version']} · {item['id'][:6]}"


def _diagnosis(formula, profile):
    info = diag.diagnose(formula)
    issues = check_expectations(profile, info, diag.diagnose(diag.DEFAULT_FORMULA))
    for col, (name, key) in zip(st.columns(3), [("시장 흐름", "mom"), ("AI 전망", "pair"), ("리포트", "report")]):
        col.metric(name, f"{info['share'][key]:.0%}")
    st.caption("표본 순위에 대한 영향도이며 실제 투자 비중이나 수익률이 아닙니다.")
    for issue in issues:
        st.warning(issue)
    return info


def _design(project, active, connected_agents, display_agent):
    st.subheader("전략 설계")
    st.caption("수식 제안 및 저장만 실행합니다. 백테스트와 포트폴리오는 별도로 요청하세요.")
    mode = st.radio("설계 방식", ["새 전략", "선택 전략 수정", "선택 전략 복제"], horizontal=True,
                    key="product_design_mode")
    prefix = "product_design_" + active["id"] + "_" + str(["새 전략", "선택 전략 수정", "선택 전략 복제"].index(mode))
    origin = product.DEFAULT if mode == "새 전략" else active
    profile = {}
    for q in QUESTIONS:
        labels = dict(q["options"])
        profile[q["key"]] = st.radio(q["text"], list(labels), index=list(labels).index(origin["profile"][q["key"]]),
                                    format_func=labels.get, horizontal=True, key=prefix + q["key"])
    note = st.text_area("추가 투자 요청", value=origin["note"], max_chars=300, key=prefix+"note")
    use_ai = st.checkbox("AI로 전략 제안받기", key=prefix+"ai", value=False)
    choices = connected_agents() if use_ai else []
    backend = st.selectbox("AI 에이전트", choices, format_func=display_agent, key=prefix+"backend") if choices else None
    if use_ai and not choices:
        st.info("연결된 CLI가 없습니다. 고급 분석의 리포트 수집에서 로그인하거나 규칙 기반으로 제안받으세요.")
    draft_key = prefix+"draft"
    formula_key = prefix+"formula"
    if st.button("전략 제안받기" if use_ai else "규칙으로 전략 만들기",
                 disabled=use_ai and not choices, type="primary", key=prefix+"propose"):
        try:
            with st.spinner("수식 제안 및 표본 진단 중"):
                result = product.propose(active, profile, note, backend, agent)
            st.session_state[draft_key] = dict(result=result, profile=profile.copy(), note=note)
            st.session_state[formula_key] = result["formula"]
        except Exception as exc:
            st.error(f"제안 실패: {exc}")
    draft = st.session_state.get(draft_key)
    if draft and (draft["profile"] != profile or draft["note"] != note):
        st.warning("성향 또는 추가 요청이 변경되었습니다. 기존 제안은 이전 입력으로 만들어졌습니다.")
    if draft:
        result = draft["result"]
        st.caption("제안 출처: " + ("AI" if result["source"] == "agent" else "규칙 기반"))
        st.write(result["explanation"])
        if result.get("stop_reason"):
            st.info(result["stop_reason"])
        for issue in result.get("issues", []):
            st.warning(issue)
    name = st.text_input("전략 이름", value="" if mode == "새 전략" else origin["name"] + (" 복제" if mode == "선택 전략 복제" else ""),
                         max_chars=80, key=prefix+"name")
    formula = st.text_area("결합 수식 (직접 수정 가능)", value=origin["formula"], max_chars=300,
                           key=formula_key, height=95)
    if st.button("수식 검사", key=prefix+"check"):
        import kr_trace as trace
        with trace.Trace("formula_check", {"surface":"product", "formula":trace.formula(formula)}) as tr:
            try:
                info = _diagnosis(formula, profile)
                tr.finish("completed", {"accepted":True, "diag":trace.diagnostic(info)})
                st.success("수식 검사 통과")
            except Exception as exc:
                tr.finish("rejected", {"accepted":False}, error=exc)
                st.error(str(exc))
    if st.button("검사 후 새 버전 저장 및 선택", type="primary", key=prefix+"save"):
        try:
            matching = draft and draft["profile"] == profile and draft["note"] == note and draft["result"]["formula"].strip() == formula.strip()
            explanation = draft["result"]["explanation"] if matching else (
                origin["explanation"] if mode != "새 전략" and origin["formula"] == formula.strip() and origin["profile"] == profile and origin["note"] == note else "")
            source = draft["result"]["source"] if matching else "copy" if mode == "선택 전략 복제" else "manual"
            parent = active if mode == "선택 전략 수정" and active["id"] != "default" else None
            record, _, issues = product.save(project, name, formula, profile, note, explanation, source, parent)
            product.activate(st.session_state, record)
            st.session_state["product_pending_selection"] = record["id"]
            st.session_state["product_notice"] = "전략 저장 완료. " + ("성향 경고: " + " / ".join(issues) if issues else "")
            st.rerun()
        except Exception as exc:
            st.error(f"저장 실패: {exc}")


def _portfolio(project, active, default_day, settings, eng, jobs, connected_agents, display_agent):
    st.subheader("맞춤 포트폴리오")
    st.caption("선택 전략으로 해당 매수일의 신규 1개 슬리브 목표 비중을 계산합니다. 전체 계좌 비중이 아닙니다.")
    date = st.date_input("매수일 (실제 KRX 거래일)", value=default_day, max_value=dt.date.today(), key="product_buy")
    key = product.result_key(active, date, settings)
    if st.button("포트폴리오 생성", type="primary", key="product_generate"):
        try:
            with st.status("포트폴리오 계산 중", expanded=True) as status:
                line = st.empty()
                product.generate(st.session_state, active, date, settings, eng, project, progress=line.info)
                status.update(label="수치 포트폴리오 준비 완료", state="complete", expanded=False)
        except Exception as exc:
            st.error(f"계산 실패: {exc}")
    result = product.matching_result(st.session_state, key)
    if result is None:
        st.info("현재 전략·매수일로 생성한 결과가 없습니다.")
        return
    st.caption(f"전략 {_label(active)} · 의사결정일 {result['decision_date']} → 매수일 {result['buy_date']}")
    holdings = eng.display_portfolio_rows(result["comparison"], held_only=True)
    c1,c2,c3 = st.columns(3)
    c1.metric("편입 종목", len(holdings))
    c2.metric("리포트 보유 종목", result["report_coverage"])
    c3.metric("20일 생성 시나리오 5% 분위", f"{result['scenario_after']['q05_20d']:.2%}")
    st.caption("생성 시나리오의 경험적 통계이며 미래 손실 확률이나 수익 보장이 아닙니다.")
    st.dataframe(pd.DataFrame(holdings), hide_index=True, use_container_width=True)
    st.download_button("포트폴리오 CSV", pd.DataFrame(result["comparison"]).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"portfolio_{date}.csv", mime="text/csv", key="product_portfolio_csv")
    if st.checkbox("AI 설명 및 독립 검증 사용", key="product_ai_enabled"):
        choices = connected_agents()
        if choices:
            backend = st.selectbox("설명 에이전트", choices, format_func=display_agent, key="product_explain_backend")
            if st.button("AI 설명 생성·독립 검증", key="product_explain"):
                try:
                    with st.status("설명 생성·독립 검증 중", expanded=True) as status:
                        line = st.empty()
                        result = product.explain(st.session_state, active, key, backend, eng, progress=line.info)
                        status.update(label="설명 처리 완료", state="complete")
                except Exception as exc:
                    st.error(f"설명 실패: {exc}")
        else:
            st.info("CLI 미연결. 로컬 설명을 계속 사용할 수 있습니다.")
    verification = result.get("verification", {})
    if verification.get("status") == "PASS":
        st.success(f"독립 검증 승인 · {verification.get('claim_count', 0)}개 주장")
    else:
        st.info("로컬 설명 또는 미승인 상태 · 독립 의미 검증 PASS가 아닙니다.")
    if result.get("agent_warning"):
        st.warning(result["agent_warning"])
    with st.expander("종목 선정 이유 및 위험 분석", expanded=True):
        st.markdown(result["explanation"])


def _research(project, active, first, last, settings, jobs):
    st.subheader("전략 연구")
    st.caption("백테스트만 실행합니다. 새 수식이나 포트폴리오를 생성하지 않습니다.")
    default_end = min(last, dt.date.today())
    period = st.radio("검증 기간", ["3개월", "6개월", "1년", "직접 설정"], index=2, horizontal=True, key="product_period")
    end = st.date_input("종료 평가일", value=default_end, max_value=dt.date.today(), key="product_end")
    if period == "직접 설정":
        start = st.date_input("시작 신호일", value=max(first, (pd.Timestamp(default_end)-pd.DateOffset(years=1)).date()),
                              max_value=dt.date.today(), key="product_start")
    else:
        start = max(first, (pd.Timestamp(end)-pd.DateOffset(months={"3개월":3,"6개월":6,"1년":12}[period])).date())
        st.caption(f"시작 신호일: {start} (컨센서스 보유 시작일 이후)")
    if st.button("백테스트 실행", type="primary", disabled=start >= end, key="product_research_run"):
        st.session_state.pop("product_job", None)
        try:
            st.session_state["product_job"] = product.research(active, start, end, settings, jobs, project)
        except Exception as exc:
            st.error(f"백테스트 시작 실패: {exc}")
    job = st.session_state.get("product_job")
    if not product.research_matches(job, active, start, end, settings):
        st.info("현재 전략·기간의 백테스트를 요청하세요. 이전 작업은 고급 분석에서 조회할 수 있습니다.")
        return

    @st.fragment(run_every="5s")
    def show():
        folder = Path(job["folder"])
        try:
            req = json.loads((folder/"request.json").read_text(encoding="utf-8"))
            if (req.get("_trace") or {}).get("request_id") != job["request_id"]:
                st.warning("이 작업은 다른 실행으로 갱신되었습니다. 고급 분석에서 확인하세요.")
                return
            state = jobs.status(folder)
            phase = state.get("status")
            if phase in ("running", "queued"):
                st.info("백테스트 실행 중 · " + str(state.get("step", "")))
                if state.get("total"):
                    st.progress(min(1., state.get("progress",0)/state["total"]))
            elif phase == "failed":
                st.error(state.get("error", "백테스트 실패"))
            elif phase == "done":
                path = Path(state["result_path"])
                metrics = json.loads((path/"metrics.json").read_text(encoding="utf-8"))
                m = metrics["after"]
                st.caption(f"전략 {_label(active)} · 실제 평가 범위 {m.get('first_signal_date')} ~ {m.get('last_mark_date')}")
                cols = st.columns(3)
                for col, label, field in zip(cols, ["누적 수익률","Sharpe","최대 낙폭"], ["total_return","sharpe","max_drawdown"]):
                    x = m.get(field)
                    col.metric(label, "N/A" if x is None else f"{x:.3f}" if field=="sharpe" else f"{x:.2%}")
                nav = pd.concat([pd.read_csv(path/"nav_before.csv",index_col=0,parse_dates=True)["nav"].rename("기본 MOM+PAIR"),
                                 pd.read_csv(path/"nav_after.csv",index_col=0,parse_dates=True)["nav"].rename("선택 전략")],axis=1)
                st.line_chart(nav)
                st.caption("편도 거래비용 반영 · 세금/슬리피지 미반영 · 과거 성과는 미래 수익을 보장하지 않습니다.")
                st.download_button("날짜별 순위·비중 CSV", (path/"daily_rank_weights.csv").read_bytes(),
                                   file_name="backtest_rank_weights.csv", mime="text/csv", key="product_bt_csv")
            else:
                st.warning("작업 상태를 확인할 수 없습니다.")
        except Exception as exc:
            st.error(f"작업 조회 실패: {exc}")
    show()


def render(project, first, last, eng, jobs, connected_agents, display_agent, *, threads, fee, fetch):
    st.title("개미구조대")
    st.caption("나의 투자 전략을 설계하고, 검증하고, 필요한 날짜에 활용하세요.")
    st.caption(f"리포트 컨센서스 보유 기간: {first} ~ {last} · 실제 KRX 거래일 및 시세는 계산 시 검증합니다.")
    rows, errors = product.list_versions(project)
    for error in errors:
        st.warning("읽을 수 없는 로컬 전략: " + error)
    active = st.session_state.setdefault("product_active", rows[0])
    options = {x["id"]:x for x in rows}
    if active["id"] not in options:
        product.activate(st.session_state, rows[0])
        active = rows[0]
        st.warning("선택했던 전략을 찾지 못해 기본 전략을 표시합니다.")
    if "product_pending_selection" in st.session_state:
        st.session_state["product_library_pick"] = st.session_state.pop("product_pending_selection")
    if st.session_state.get("product_library_pick", active["id"]) not in options:
        st.session_state["product_library_pick"] = active["id"]
    with st.container(border=True):
        st.subheader("나의 전략 보관함")
        a,b = st.columns([4,1])
        picked = a.selectbox("저장된 전략·버전", list(options), index=list(options).index(active["id"]),
                             format_func=lambda x:_label(options[x]), key="product_library_pick")
        if b.button("불러오기", key="product_load"):
            try:
                product.activate(st.session_state, product.load(project, picked))
                st.session_state["product_notice"] = "전략 불러오기 완료 (모델 계산 없음)"
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        st.text("현재 선택: " + _label(active))
        if active.get("explanation"):
            st.write(active["explanation"])
        with st.expander("현재 수식 및 저장 정보"):
            st.code(active["formula"], language="text")
            st.caption("로컬 파일에 버전별로 보관됩니다. 공개 Git에는 포함하지 않습니다.")
        if st.session_state.get("product_notice"):
            st.info(st.session_state.pop("product_notice"))
    section = st.radio("무엇을 하시겠어요?", ["포트폴리오", "전략 연구", "전략 설계"], horizontal=True, key="product_section")
    config = dict(K=eng.FIXED_K, seed=eng.FIXED_SEED, threads=int(threads), fetch=bool(fetch))
    if section == "포트폴리오":
        day = min(dt.date.today(), last + dt.timedelta(days=1))
        while day.weekday() >= 5:
            day -= dt.timedelta(days=1)
        _portfolio(project, active, day, config, eng, jobs, connected_agents, display_agent)
    elif section == "전략 연구":
        _research(project, active, first, last, {**config, "fee_bps_side":float(fee)}, jobs)
    else:
        _design(project, active, connected_agents, display_agent)
