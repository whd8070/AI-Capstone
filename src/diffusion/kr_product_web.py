"""Product home; all heavy operations are explicit independent button actions."""
from __future__ import annotations

import datetime as dt
import json
import os
from pathlib import Path

import pandas as pd
import altair as alt
import streamlit as st

import kr_product as product
import kr_report_auto as report_auto
import kr_product_progress as progress_ui
import kr_formula_agent as agent
import kr_formula_diag as diag
from kr_cli_onboarding import launch_terminal, onboarding_hint
from kr_formula_survey import QUESTIONS, check_expectations


PAGES = {
    "home": "홈",
    "design": "나만의 전략 만들기",
    "research": "과거 투자 성과 확인",
    "portfolio": "추천 종목·비중 받기",
    "connection": "설정 · AI 연결 및 데이터",
}
TASKS = {
    "design": ("어떤 정보를 믿고 투자할지 정해 보세요.", "성향에 맞는 투자 기준을 제안받고 이름을 붙여 저장합니다.", "새 전략 만들기"),
    "research": ("이 전략의 과거 성과가 궁금한가요?", "기간을 선택해 수익률, 변동성, 손실 위험을 비교합니다.", "성과 확인하기"),
    "portfolio": ("어떤 종목을 얼마나 담을지 알고 싶나요?", "매수일의 추천 비중과 AI가 설명하는 선정 이유·위험을 확인합니다.", "포트폴리오 받기"),
}


def go(page):
    st.session_state["app_page"] = page


def remember_inputs():
    """Keep editable inputs when their page is not mounted; never keep button state."""
    keys = ("product_library_pick", "product_design_mode", "product_buy", "product_period",
            "product_end", "product_start", "product_explain_backend", "product_smoke")
    suffixes = ("base", "trust", "report_use", "conflict", "note", "method", "backend", "name", "formula", "min_weight")
    for key in list(st.session_state):
        if key in keys or (key.startswith("product_design_") and
                           key.endswith(suffixes) and not key.endswith("draft")):
            st.session_state[key] = st.session_state[key]


def _label(item):
    return f"{item['name']} · v{item['version']}"


def _option_label(item, pinned=False):
    label = _label(item) if item["id"] == "default" else f"{_label(item)} · {item['id'][:6]}"
    return ("📌 " if pinned else "") + label


def _connection_link(key):
    st.button("AI 연결 설정으로 이동", key=key, on_click=go, args=("connection",))


def connection_page(project, get_llm_status):
    st.title("설정 · AI 연결 및 데이터")
    st.caption("AI에게 전략을 제안받거나 포트폴리오의 선정 이유를 설명받으려면 한 가지 AI를 연결하세요.")
    st.info("이미 연결된 모델이 있다면 추가 설치는 필요 없습니다. 계정 인증은 공식 CLI에서만 진행하며 이 화면에서 비밀번호나 토큰을 받지 않습니다.")
    if st.button("연결 상태 다시 확인", type="primary", key="product_connection_recheck"):
        get_llm_status.clear()
        st.session_state.pop("product_connection_snapshot", None)
    with st.spinner("AI 설치 및 로그인 상태 확인 중"):
        states = get_llm_status()
    st.session_state["product_connection_snapshot"] = states
    for col, key, name, desc in zip(st.columns(2), ("codex", "claude"), ("Codex", "Claude"),
                                    ("OpenAI의 Codex CLI", "Anthropic의 Claude Code CLI")):
        with col:
            with st.container(border=True):
                st.subheader(name)
                st.caption(desc)
                state = states[key]
                if state.get("ready"):
                    st.success("연결 완료 · 사용 가능")
                else:
                    st.warning(state.get("message", "상태 확인 실패"))
                    st.caption(onboarding_hint(key, state))
                    if os.name == "nt":
                        a, b = st.columns(2)
                        for cell, action, label, disabled in [
                            (a, "install", "설치 창 열기", state.get("state") == "not_logged_in"),
                            (b, "login", "로그인 창 열기", state.get("state") == "not_installed"),
                        ]:
                            if cell.button(label, key=f"product_cli_{key}_{action}", disabled=disabled):
                                try:
                                    st.info(launch_terminal(key, action, project))
                                except Exception as exc:
                                    st.error(f"창을 열지 못했습니다: {exc}")
                    else:
                        st.caption("터미널에서 설치와 로그인을 완료한 뒤 상태를 다시 확인하세요.")
    st.caption("설치·로그인을 완료한 뒤 이 페이지에서 연결 상태 다시 확인을 누르세요. 연결은 전략 제안과 AI 포트폴리오 설명에 공통으로 반영됩니다.")
    with st.expander("직접 설치·로그인 / 문제 해결"):
        st.markdown("**Windows · Codex**")
        st.code("irm https://chatgpt.com/codex/install.ps1 | iex\ncodex login\ncodex login status", language="powershell")
        st.markdown("**Windows · Claude**")
        st.code("winget install --id Anthropic.ClaudeCode --exact\nclaude auth login\nclaude auth status", language="powershell")
        st.markdown("**macOS**")
        st.code("npm install -g @openai/codex\ncodex login\n# Claude: bash ./setup_claude_mac.sh\nclaude auth login", language="bash")
        st.caption("VS Code 확장 로그인과 CLI 로그인은 별개일 수 있습니다. 연결 문제가 계속되면 웹 서버를 재시작하세요.")
    a,b = st.columns(2)
    a.button("전략 만들기로 이동", key="product_connected_design", on_click=go, args=("design",), use_container_width=True)
    b.button("추천 종목·비중 받기", key="product_connected_portfolio", on_click=go, args=("portfolio",), use_container_width=True)


def _diagnosis(formula, profile):
    info = diag.diagnose(formula)
    issues = check_expectations(profile, info, diag.diagnose(diag.DEFAULT_FORMULA))
    for col, (name, key) in zip(st.columns(3), [("시장 흐름", "mom"), ("AI 전망", "pair"), ("리포트", "report")]):
        col.metric(name, f"{info['share'][key]:.0%}")
    st.caption("표본 순위에 대한 영향도이며 실제 투자 비중이나 수익률이 아닙니다.")
    st.caption(f"기본 수식과 순위 유사도: {info['similarity_to_default'] if info['similarity_to_default'] is not None else 'N/A'} · 상위 10종목 중복 {info['top10_overlap_with_default']}개 · 다음 거래일 상위 종목 유지 {info['top10_kept_next_day']}개")
    for issue in issues:
        st.warning(issue)
    return info


def _design(project, active, connected_agents, display_agent):
    st.title("나만의 전략 만들기")
    st.caption("투자 성향을 선택하면 종목을 고르는 기준을 제안합니다. 전략을 저장해 언제든 재사용할 수 있어요.")
    mode = st.radio("설계 방식", ["새 전략", "선택 전략 수정", "선택 전략 복제"], horizontal=True,
                    key="product_design_mode")
    prefix = "product_design_" + active["id"] + "_" + str(["새 전략", "선택 전략 수정", "선택 전략 복제"].index(mode))
    origin = product.DEFAULT if mode == "새 전략" else active
    st.markdown("#### 1. 나의 투자 성향")
    profile = {}
    for q in QUESTIONS:
        labels = dict(q["options"])
        profile[q["key"]] = st.radio(q["text"], list(labels), index=list(labels).index(origin["profile"][q["key"]]),
                                    format_func=labels.get, horizontal=True, key=prefix + q["key"])
    note = st.text_area("추가 투자 요청", value=origin["note"], max_chars=300, key=prefix+"note")
    st.markdown("**포트폴리오 편입 규칙**")
    min_weight = st.number_input("최소 종목 비중 (%)", min_value=0., max_value=10., step=.1,
                                 value=float(origin.get("min_weight_pct",0.)), format="%.2f", key=prefix+"min_weight")
    st.caption("0%는 제외하지 않음. 예: 0.50% 미만 종목을 제외하고 남은 비중을 비례 재분배합니다. 과거 성과와 실제 포트폴리오에 동일하게 적용됩니다. AI가 임의 변경하지 않습니다.")
    st.markdown("#### 2. 전략 제안받기")
    choices = connected_agents()
    method = st.radio("제안 방법", ["AI 맞춤 제안", "규칙 기반 (AI 없이)"],
                      index=0 if choices else 1, horizontal=True, key=prefix+"method")
    use_ai = method == "AI 맞춤 제안"
    backend = st.selectbox("사용할 AI", choices, format_func=display_agent, key=prefix+"backend") if use_ai and choices else None
    if not choices:
        st.info("AI 연결이 필요하면 아래에서 설정하세요. 연결 없이 규칙 기반 제안을 사용할 수 있습니다.")
        _connection_link(prefix+"connect")
    elif not use_ai:
        st.caption("추가 요청은 AI 제안에서만 반영됩니다. 규칙 기반은 네 가지 성향 선택을 사용합니다.")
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
        with st.expander("AI 제안·수식 검사 상세"):
            st.caption(f"호출 {result.get('usage',{}).get('calls',0)}회 · 토큰 {result.get('usage',{}).get('tokens',0)}")
            for attempt in result.get("attempts", []):
                st.code(attempt.get("formula", ""), language="text")
                if attempt.get("error"):
                    st.error(attempt["error"])
                for issue in attempt.get("issues", []):
                    st.warning(issue)
            st.json(result["diag"], expanded=False)
    st.markdown("#### 3. 투자 기준 확인 및 저장")
    if draft:
        info = draft["result"]["diag"]
        for col, (label, key) in zip(st.columns(3), [("시장 흐름","mom"), ("AI 전망","pair"), ("리포트","report")]):
            col.metric(label, f"{info['share'][key]:.0%}")
        st.caption("제안 수식의 표본 순위 영향도입니다. 투자 비중이 아닙니다.")
    else:
        st.info("위에서 전략을 제안받거나 기존 수식을 직접 수정할 수 있습니다.")
    name = st.text_input("전략 이름", value="" if mode == "새 전략" else origin["name"] + (" 복제" if mode == "선택 전략 복제" else ""),
                         placeholder="예: 리포트 보수형", max_chars=80, key=prefix+"name")
    with st.expander("결합 수식 보기·직접 수정", expanded=True):
        formula = st.text_area("종목 순위 계산 수식", value=origin["formula"], max_chars=300,
                               key=formula_key, height=95)
        st.caption("수식은 종목을 고르는 기준이며 투자 비중을 직접 정하지 않습니다.")
    if draft and draft["result"]["formula"].strip() != formula.strip():
        st.warning("제안 수식이 수정되었습니다. 위의 제안 설명과 영향도는 수정 전 수식의 값입니다.")
    if st.button("수식 안전성·영향도 검사", key=prefix+"check"):
        import kr_trace as trace
        with trace.Trace("formula_check", {"surface":"product", "formula":trace.formula(formula)}) as tr:
            try:
                info = _diagnosis(formula, profile)
                tr.finish("completed", {"accepted":True, "diag":trace.diagnostic(info)})
                st.success("수식 검사 통과")
            except Exception as exc:
                tr.finish("rejected", {"accepted":False}, error=exc)
                st.error(str(exc))
    if st.button("검사 후 내 전략에 저장", type="primary", key=prefix+"save", use_container_width=True):
        try:
            matching = draft and draft["profile"] == profile and draft["note"] == note and draft["result"]["formula"].strip() == formula.strip()
            explanation = draft["result"]["explanation"] if matching else (
                origin["explanation"] if mode != "새 전략" and origin["formula"] == formula.strip() and origin["profile"] == profile and origin["note"] == note else "")
            source = draft["result"]["source"] if matching else "copy" if mode == "선택 전략 복제" else "manual"
            parent = active if mode == "선택 전략 수정" and active["id"] != "default" else None
            record, _, issues = product.save(project, name, formula, profile, note, explanation, source, parent,
                                             min_weight_pct=min_weight)
            product.activate(st.session_state, record)
            st.session_state["product_pending_selection"] = record["id"]
            st.session_state["product_notice"] = "전략 저장 완료. " + ("성향 경고: " + " / ".join(issues) if issues else "")
            st.session_state["product_go_home"] = True
            st.rerun()
        except Exception as exc:
            st.error(f"저장 실패: {exc}")


def _run_progress(kind, work):
    label = st.empty()
    detail = st.empty()
    bar = st.progress(0.)
    def render(stage, done, total, elapsed, phase_elapsed, message):
        label.markdown(f"**{stage}**")
        detail.caption(f"전체 경과 {int(elapsed)}초 · 현재 단계 {int(phase_elapsed)}초" +
                       (f" · {message}" if message else ""))
        bar.progress(min(1., done/total),
                     text=f"완료 단계 {done}/{total} (최대 단계 기준, 시간 비율 아님)")
    try:
        result = progress_ui.run(work, render, kind)
        bar.progress(1., text="처리 완료")
        return result
    except Exception:
        bar.empty()
        raise


def _portfolio(project, active, default_day, settings, eng, jobs, connected_agents, display_agent):
    st.title("추천 종목·비중 받기")
    st.caption("선택한 전략을 기준으로 어떤 종목을 얼마나 담을지 계산하고, 선정 이유와 위험을 AI 분석으로 확인합니다.")
    with st.container(border=True):
        st.markdown("#### 1. 포트폴리오 기준일")
        date = st.date_input("매수일 (실제 KRX 거래일)", value=default_day, max_value=dt.date.today(), key="product_buy")
        st.caption("매수일 직전 거래일까지의 정보 사용 · 신규 1개 슬리브 내부 비중(전체 계좌 비중 아님)")
        st.caption("기존 실측 예: 수치 계산 약 2~15초(데이터·모델 캐시 준비 시). 첫 다운로드·추론은 더 오래 걸릴 수 있습니다.")
        key = product.result_key(active, date, settings)
        if st.button("추천 종목 및 비중 계산", type="primary", key="product_generate", use_container_width=True):
            try:
                with st.status("포트폴리오 계산 중", expanded=True) as status:
                    # Worker only receives a plain state dict, never Streamlit state.
                    local = {k:st.session_state.pop(k) for k in ("product_result","product_result_key") if k in st.session_state}
                    context=report_auto.prepare(project,active,date,"portfolio",fetch=settings["fetch"])
                    if context["reason"]=="queued":
                        st.info("리포트 갱신을 백그라운드에서 시작했습니다. 이번 계산은 기존 검증 데이터로 진행합니다.")
                    _run_progress("portfolio", lambda report: product.generate(local, active, date, settings, eng, project, progress=report,report_context=context))
                    st.session_state.update(local)
                    status.update(label="추천 종목 및 비중 계산 완료", state="complete", expanded=False)
            except Exception as exc:
                st.error(f"계산 실패: {exc}")
    result = product.matching_result(st.session_state, key)
    if result:
        st.caption(f"전략 {_label(active)} · 의사결정일 {result['decision_date']} → 매수일 {result['buy_date']}")
        if result.get("report_snapshot"):
            meta=result["report_snapshot"]
            st.caption(f"계산에 사용한 리포트 데이터: {meta['latest_report_date']} · 버전 {meta['version'][:12]}")
            _snapshot_notice(project,meta["version"])
        if result.get("report_policy"):
            policy=result["report_policy"]; counts=policy["counts"]
            st.caption(f"최근 리포트 확인 기간 {policy['window_start']} ~ {policy['window_end']} · 최근 목표가 {counts['recent_5_sessions']}개 · 기존 컨센서스 {counts['legacy_90d']}개 · 중립 {counts['neutral_missing']}개")
        holdings = eng.display_portfolio_rows(result["comparison"], held_only=True)
        c1,c2,c3 = st.columns(3)
        c1.metric("편입 종목", len(holdings))
        c2.metric("리포트 보유 종목", result["report_coverage"])
        c3.metric("20일 생성 시나리오 5% 분위", f"{result['scenario_after']['q05_20d']:.2%}")
        st.caption("생성 시나리오의 경험적 통계이며 미래 손실 확률이나 수익 보장이 아닙니다.")
        policy = result.get("allocation_policy")
        if policy:
            st.info(f"최소 {policy['min_weight_pct']:.2f}% · {policy['original_count']}개 → {policy['final_count']}개 · "
                    f"제외 비중 {policy['removed_weight_pct']:.2f}% 비례 재분배")
            st.caption(f"과거 시나리오 CVaR 위험값(낮을수록 작음): {policy['historical_cvar90_before']:.2%} → "
                       f"{policy['historical_cvar90_after']:.2%} · 재최적화하지 않아 원래 위험 목표는 보장되지 않습니다.")
    with st.container(border=True):
        st.markdown("#### 2. AI 투자 분석 · 독립 검증")
        st.write("왜 이 종목들이 선택됐는지, 리포트 근거와 투자 비중, 위험 및 불확실성을 설명합니다. 별도 검증을 거친 설명만 승인됩니다.")
        choices = connected_agents()
        backend = None
        if choices:
            backend = st.selectbox("분석에 사용할 AI", choices, format_func=display_agent, key="product_explain_backend")
        else:
            st.warning("AI 미연결 · 계산 및 로컬 설명은 계속 사용할 수 있습니다.")
            _connection_link("product_portfolio_connect")
        if result is None:
            st.caption("1번에서 추천 종목과 비중을 먼저 계산하면 AI 분석을 실행할 수 있습니다.")
        st.caption("기존 실측 예: AI 설명·검증 약 2~6분, 재시도 또는 오류 시 더 길어질 수 있습니다. 최대 3회 설명·검증하며 수치 재추론은 하지 않습니다.")
        if st.button("AI 선정 이유·위험 분석 시작", type="primary", key="product_explain",
                     disabled=result is None or backend is None, use_container_width=True):
            try:
                with st.status("AI 설명 생성 및 독립 검증 중", expanded=True) as status:
                    local = {"product_result":result, "product_result_key":key}
                    result = _run_progress("ai", lambda report: product.explain(local, active, key, backend, eng, progress=report))
                    st.session_state["product_result"] = result
                    passed = result.get("verification", {}).get("status") == "PASS"
                    status.update(label="AI 분석 및 검증 완료" if passed else "AI 미승인 · 로컬 설명으로 대체",
                                  state="complete" if passed else "error", expanded=False)
            except Exception as exc:
                st.error(f"AI 분석 실패: {exc}")
        if result:
            verification = result.get("verification", {})
            if verification.get("status") == "PASS":
                st.success(f"AI 독립 검증 승인 · {verification.get('claim_count', 0)}개 주장")
                st.caption("검증 모델: " + str(verification.get("backend", "-")))
                with st.container(height=440, border=False):
                    st.markdown(result["explanation"])
                st.download_button("AI 분석 리포트 다운로드", result["explanation"],
                                   file_name=f"explanation_{date}.txt", mime="text/plain", key="product_ai_report")
            else:
                st.info("데이터 기반 로컬 설명 · 독립 AI 의미 검증 PASS 상태가 아닙니다.")
                with st.expander("현재 로컬 계산 근거 보기"):
                    st.markdown(result["explanation"])
            if result.get("agent_warning"):
                st.warning(result["agent_warning"])
    st.markdown("#### 3. 추천 종목 및 목표 비중")
    if result is None:
        st.info("아직 현재 전략·매수일의 계산 결과가 없습니다.")
        return
    held_only = st.checkbox("편입 종목만 표시", value=True, key="product_holdings_only")
    st.dataframe(pd.DataFrame(eng.display_portfolio_rows(result["comparison"], held_only=held_only)), hide_index=True, use_container_width=True)
    with st.expander("상세 분석 · 시나리오, 순위 및 검증 근거"):
        scenarios = []
        for label, field in [("기본 MOM+PAIR","scenario_before"),("선택 전략","scenario_after")]:
            values = result.get(field, {})
            scenarios.append({"전략":label, **{name:f"{values[key]:.2%}" for key,name in [("mean_20d","평균"),("median_20d","중앙값"),("q05_20d","하위 5%"),("simulated_loss_frequency","음수 시나리오 비율")] if key in values}})
        st.dataframe(pd.DataFrame(scenarios), hide_index=True)
        st.caption("생성 시나리오의 경험적 통계이며 실제 확률 보정 결과가 아닙니다.")
        items = result.get("analysis_facts",{}).get("holdings",[])
        if items:
            st.dataframe(pd.DataFrame(items), hide_index=True)
        st.markdown("**검증 기록**")
        st.json(result.get("verification",{}), expanded=False)
        st.markdown("**사용한 리포트 근거**")
        st.json(result.get("compact",[]), expanded=False)
        st.markdown("**계산 단계별 소요 시간**")
        st.json(result.get("stage_seconds",{}), expanded=False)
        st.download_button("현재 설명 TXT", result["explanation"], file_name=f"explanation_{date}.txt", key="product_all_explanation")
    st.download_button("포트폴리오 CSV 다운로드", pd.DataFrame(result["comparison"]).to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"portfolio_{date}.csv", mime="text/csv", key="product_portfolio_csv")


def _research(project, active, first, last, settings, jobs):
    st.title("과거 투자 성과 확인")
    st.caption("선택 전략을 과거 시장에 적용해 성과와 위험을 비교합니다. 추천 종목 계산이나 AI 제안은 실행하지 않습니다.")
    st.markdown("#### 1. 성과를 확인할 기간")
    st.caption(f"최소 편입 비중: {active.get('min_weight_pct',0.):.2f}% · 선택 전략에 저장된 규칙으로 매 신호일 계산")
    default_end = min(last, dt.date.today())
    period = st.radio("검증 기간", ["3개월", "6개월", "1년", "직접 설정"], index=2, horizontal=True, key="product_period")
    end = st.date_input("종료 평가일", value=default_end, max_value=dt.date.today(), key="product_end")
    if period == "직접 설정":
        start = st.date_input("시작 신호일", value=max(first, (pd.Timestamp(default_end)-pd.DateOffset(years=1)).date()),
                              max_value=dt.date.today(), key="product_start")
    else:
        start = max(first, (pd.Timestamp(end)-pd.DateOffset(months={"3개월":3,"6개월":6,"1년":12}[period])).date())
        st.caption(f"시작 신호일: {start} (컨센서스 보유 시작일 이후)")
    smoke = st.checkbox("빠른 점검 · 처음 5개 신호만 계산 (정식 성과 아님)", key="product_smoke")
    if st.button("과거 성과 분석 시작", type="primary", disabled=start >= end, key="product_research_run", use_container_width=True):
        st.session_state.pop("product_job", None)
        try:
            context=report_auto.prepare(project,active,end,"backtest",fetch=settings["fetch"],smoke=smoke)
            if context["reason"]=="queued":
                st.info("리포트 갱신은 별도로 실행되며 이번 백테스트 데이터 버전은 고정됩니다.")
            st.session_state["product_job"] = product.research(active, start, end, settings, jobs, project, max_signals=5 if smoke else None,report_context=context)
        except Exception as exc:
            st.error(f"백테스트 시작 실패: {exc}")
    st.markdown("#### 2. 성과 분석 결과")
    current = st.session_state.get("product_job")
    job = current if product.research_matches(current, active, start, end, settings, max_signals=5 if smoke else None) else None
    if job is None:
        st.info("현재 선택한 전략·기간·설정의 결과가 없습니다. 이전 작업은 아래에서 별도로 확인하세요.")
    else:
        _job_view(Path(job["folder"]), jobs, request_id=job["request_id"])
    with st.expander("이전 백테스트 작업 보기"):
        if jobs is not None:
            folders = sorted((x for x in jobs.jobs_root(project).iterdir() if x.is_dir() and (x/"request.json").exists()),
                             key=lambda x:x.stat().st_mtime, reverse=True)
            if folders:
                def title(folder):
                    try:
                        req = json.loads((folder/"request.json").read_text(encoding="utf-8"))
                        return f"{req.get('start')} ~ {req.get('end')} · {jobs.status(folder).get('status')} · {folder.name}"
                    except (ValueError,OSError):
                        return folder.name
                chosen = st.selectbox("저장된 이전 작업", folders, format_func=title, key="product_history_pick")
                st.caption("이전 작업의 수식과 설정은 현재 선택한 전략과 다를 수 있습니다.")
                _job_view(chosen, jobs, historical=True)
            else:
                st.caption("이전 작업이 없습니다.")


def performance_chart(nav, kind="return"):
    """Fixed axes and full-height date hit areas: no zoom/pan or line-only hover."""
    import math
    frame = nav.copy().sort_index()
    values = frame - 1 if kind == "return" else frame / frame.cummax() - 1
    values.index.name = "date"
    dates = values.index
    title = "누적 수익률" if kind == "return" else "고점 대비 하락률"
    height = 320

    # Ticks at observed dates only. Short smoke tests must show individual days,
    # not repeated month labels; tiny returns must not all round to 0%.
    n = len(dates)
    ticks = [dates[round(i*(n-1)/max(1,min(n,7)-1))] for i in range(min(n,7))]
    span_days = (dates[-1] - dates[0]).days
    date_format = "%m-%d" if span_days <= 90 and dates[0].year == dates[-1].year else "%Y-%m-%d" if span_days <= 365 else "%Y-%m"
    if len({x.strftime(date_format) for x in ticks}) != len(ticks):
        date_format = "%Y-%m-%d"
    finite = values.stack().dropna()
    spread = max(0., float(finite.max())) - min(0., float(finite.min())) if len(finite) else 0.
    decimals = min(8, max(2 if spread < .05 else 0, math.ceil(-math.log10(spread*100/5)))) if spread > 0 else 2
    pct_format = f".{decimals}%"

    # Each actual trading date owns a horizontal interval bounded by adjacent
    # midpoints. A nearly transparent rect covers the entire chart height,
    # so hovering far above or below either line still shows BOTH observations.
    half_day = pd.Timedelta(hours=12)
    left = [dates[0]-(dates[1]-dates[0])/2 if n>1 else dates[0]-half_day]
    left += [dates[i-1]+(dates[i]-dates[i-1])/2 for i in range(1,n)]
    right = left[1:]+[dates[-1]+(dates[-1]-dates[-2])/2 if n>1 else dates[-1]+half_day]
    wide = values.reset_index().rename(columns={"기본 MOM+PAIR":"baseline","선택 전략":"selected"})
    wide["left"] = left
    wide["right"] = right
    wide["difference"] = 100*(wide["selected"]-wide["baseline"])
    def temporal(x):
        return alt.DateTime(year=x.year,month=x.month,date=x.day,hours=x.hour,minutes=x.minute,seconds=x.second)
    domain = [temporal(left[0]),temporal(right[-1])]
    axis = alt.Axis(format=date_format, values=[temporal(x) for x in ticks],
                    labelAngle=0, grid=False, labelOverlap="greedy")
    xscale = alt.Scale(domain=domain, nice=False)
    long = values.reset_index().melt(id_vars="date", var_name="strategy", value_name="value")
    lines = (alt.Chart(long).mark_line(strokeWidth=2.4, clip=True)
             .encode(x=alt.X("date:T", title=None, axis=axis, scale=xscale),
                     y=alt.Y("value:Q", title=title, axis=alt.Axis(format=pct_format,tickCount=5), scale=alt.Scale(zero=True)),
                     color=alt.Color("strategy:N", title=None,
                         scale=alt.Scale(domain=["기본 MOM+PAIR","선택 전략"], range=["#64748b","#2563eb"]),
                         legend=alt.Legend(orient="top", direction="horizontal"))))
    hit = (alt.Chart(wide).mark_rect(color="#2563eb", opacity=.002, clip=True)
           .encode(x=alt.X("left:T", title=None, axis=axis, scale=xscale),
                   x2=alt.X2("right:T"), y=alt.value(0), y2=alt.value(height),
                   tooltip=[alt.Tooltip("date:T", title="날짜", format="%Y-%m-%d"),
                            alt.Tooltip("baseline:Q", title="기본 MOM+PAIR", format=f".{max(2,decimals)}%"),
                            alt.Tooltip("selected:Q", title="선택 전략", format=f".{max(2,decimals)}%"),
                            alt.Tooltip("difference:Q", title="전략 차이 (%p)", format="+.2f")]))
    return (alt.layer(lines, hit).properties(height=height, background="#FFFFFF")
            .configure_view(fill="#FFFFFF", stroke=None)
            .configure_axis(labelColor="#475569", titleColor="#334155", domainColor="#CBD5E1",
                            tickColor="#CBD5E1", gridColor="#E2E8F0", labelFontSize=12, titleFontSize=12)
            .configure_legend(labelColor="#334155", titleColor="#334155", labelFontSize=12))


def _job_view(folder, jobs, request_id=None, historical=False):
    prefix = "product_history" if historical else "product_current"
    try:
        req = json.loads((folder/"request.json").read_text(encoding="utf-8"))
        if request_id is not None and (req.get("_trace") or {}).get("request_id") != request_id:
            st.warning("다른 요청으로 갱신된 작업입니다. 이전 작업 목록에서 확인하세요.")
            return
        state = jobs.status(folder)
        st.caption(f"요청 기간 {req.get('start')} ~ {req.get('end')} · 최소 비중 {req.get('min_weight_pct',0.):.2f}%")
        if req.get("max_signals"):
            st.warning(f"빠른 점검: 최대 {req['max_signals']}개 신호 · 정식 기간 성과 아님")
        with st.expander("계산 수식 및 실행 설정"):
            st.code(req.get("formula") or "수식 도입 전 작업", language="text")
            st.caption(f"편도 수수료 {req.get('fee_bps_side','-')}bp · K={req.get('K','-')} · seed={req.get('seed','-')}")
        if state.get("status") in ("running","queued"):
            @st.fragment(run_every="3s")
            def poll():
                now = jobs.status(folder)
                if now.get("status") not in ("running","queued"):
                    st.rerun()
                st.info("백테스트 실행 중 · " + str(now.get("step","")))
                if now.get("total"):
                    st.progress(min(1.,now.get("progress",0)/now["total"]),
                                text=f"{now.get('progress',0)}/{now['total']} 신호")
                else:
                    st.caption("작업 시작 대기 또는 초기 데이터 처리 중입니다. 장시간 진행이 없으면 실행 로그를 확인하세요.")
            poll()
        elif state.get("status") == "failed":
            st.error(state.get("error","백테스트 실패"))
        elif state.get("status") == "done":
            path = Path(state["result_path"])
            metrics = json.loads((path/"metrics.json").read_text(encoding="utf-8"))
            base, m = metrics["before"],metrics["after"]
            if metrics.get("report_snapshot"):
                meta=metrics["report_snapshot"]
                st.caption(f"계산에 사용한 리포트 데이터: {meta['latest_report_date']} · 버전 {meta['version'][:12]}")
            st.caption(f"실제 평가 범위 {m.get('first_signal_date')} ~ {m.get('last_mark_date')}")
            if m.get("requested_end_date") != m.get("effective_end_date"):
                st.info(f"종료일 조정: {m.get('requested_end_date')} → {m.get('effective_end_date')}")
            fields = [("누적 수익률","total_return"),("Sharpe","sharpe"),("최대 낙폭","max_drawdown")]
            for col,(label,field) in zip(st.columns(3),fields):
                x, b = m.get(field),base.get(field)
                fmt = lambda n: "N/A" if n is None else f"{n:.3f}" if field=="sharpe" else f"{n:.2%}"
                col.metric(label,fmt(x), help=f"기본 MOM+PAIR: {fmt(b)}")
            nav = pd.concat([pd.read_csv(path/"nav_before.csv",index_col=0,parse_dates=True)["nav"].rename("기본 MOM+PAIR"),
                             pd.read_csv(path/"nav_after.csv",index_col=0,parse_dates=True)["nav"].rename("선택 전략")],axis=1)
            graph = st.radio("그래프", ["누적 수익률","고점 대비 하락률"], horizontal=True, key=prefix+"_chart")
            st.altair_chart(performance_chart(nav,"return" if graph=="누적 수익률" else "drawdown"), use_container_width=True, theme=None)
            st.caption("그래프 안에서 마우스를 움직이면 가까운 거래일의 두 전략 수치와 차이를 함께 확인할 수 있습니다. 휠 확대는 사용하지 않습니다.")
            rows=[]
            for label,field in fields+[("연환산 수익률","annualized_return"),("연환산 변동성","annual_volatility"),("총 거래비용","total_fees")]:
                def fmt(x):
                    return "N/A" if x is None else f"{x:.3f}" if field=="sharpe" else f"{x:.6f} NAV" if field=="total_fees" else f"{x:.2%}"
                rows.append({"지표":label,"기본 MOM+PAIR":fmt(base.get(field)),"선택 전략":fmt(m.get(field))})
            st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
            st.caption("편도 거래비용 반영 · 세금/슬리피지 미반영 · 과거 성과는 미래 수익을 보장하지 않습니다.")
            with st.expander("날짜별 순위·비중 상세"):
                st.dataframe(pd.read_csv(path/"daily_rank_weights.csv",dtype={"stock_code":str}),hide_index=True)
            st.download_button("날짜별 순위·비중 CSV", (path/"daily_rank_weights.csv").read_bytes(),
                               file_name="backtest_rank_weights.csv", mime="text/csv", key=prefix+"_csv")
        else:
            st.warning("작업 상태를 확인할 수 없습니다.")
        with st.expander("실행 로그 (최근 30줄)"):
            log = folder/"worker.log"
            if log.exists():
                st.code("\n".join(log.read_text(encoding="utf-8",errors="replace").splitlines()[-30:]))
    except Exception as exc:
        st.error(f"작업 조회 실패: {exc}")


def _library(project, *, compact=False):
    rows, errors = product.list_versions(project)
    for error in errors:
        st.warning("읽을 수 없는 로컬 전략: " + error)
    active = st.session_state.setdefault("product_active", rows[0])
    pins = product.pinned_ids(project)
    options = {x["id"]:x for x in product.ordered_versions(project, rows)}
    if active["id"] not in options:
        product.activate(st.session_state, rows[0])
        active = rows[0]
        st.warning("선택했던 전략을 찾지 못해 기본 전략을 표시합니다.")
    if "product_pending_selection" in st.session_state:
        st.session_state["product_library_pick"] = st.session_state.pop("product_pending_selection")
    if st.session_state.get("product_library_pick", active["id"]) not in options:
        st.session_state["product_library_pick"] = active["id"]
    with st.container(border=True):
        st.markdown("**사용할 투자 전략**" if compact else "#### 내 전략 보관함")
        st.caption("저장된 전략을 선택하고 불러오세요. 전략을 바꾸기 전에는 기존 선택이 유지됩니다.")
        a,b = st.columns([4,1])
        picked = a.selectbox("저장된 전략·버전", list(options), index=list(options).index(active["id"]),
                             format_func=lambda x:_option_label(options[x], x in pins), key="product_library_pick",
                             label_visibility="collapsed")
        if b.button("불러오기", key="product_load", use_container_width=True):
            try:
                product.activate(st.session_state, product.load(project, picked))
                st.session_state["product_notice"] = "전략 불러오기 완료 · 별도 AI/모델 계산 없음"
                st.rerun()
            except Exception as exc:
                st.error(str(exc))
        if not compact:
            st.caption("목록에서 고른 전략을 관리합니다. 고정/고정 해제는 현재 적용 전략을 변경하지 않습니다.")
            pin, remove = st.columns(2)
            if pin.button("고정 해제" if picked in pins else "상단 고정", key="product_pin",
                          disabled=picked=="default", use_container_width=True):
                try:
                    product.set_pinned(project, picked, picked not in pins)
                    st.session_state["product_pending_selection"] = picked
                    st.session_state["product_notice"] = "고정을 해제했습니다." if picked in pins else "전략을 상단에 고정했습니다."
                    st.rerun()
                except (ValueError,OSError) as exc:
                    st.error(str(exc))
            if remove.button("전략 삭제", key="product_delete", disabled=picked=="default", use_container_width=True):
                st.session_state["product_delete_target"] = picked
            target = st.session_state.get("product_delete_target")
            if target is not None and target != picked:
                st.session_state.pop("product_delete_target", None)
            elif target is not None and target != "default" and target in options:
                st.warning(f"'{_label(options[target])}' 버전만 삭제할까요? "
                           "다른 버전과 과거 성과 기록은 유지됩니다. 현재 적용 중이라면 기본 전략으로 전환합니다.")
                yes, no = st.columns(2)
                if yes.button("삭제 확인", key="product_delete_confirm", use_container_width=True):
                    try:
                        product.delete(project, target)
                        product.after_delete(st.session_state, target)
                        st.session_state.pop("product_delete_target", None)
                        st.session_state["product_pending_selection"] = st.session_state["product_active"]["id"]
                        st.session_state["product_notice"] = "전략을 보관함에서 삭제했습니다. 과거 계산 기록은 보존했습니다."
                        st.rerun()
                    except (ValueError,OSError) as exc:
                        st.error(str(exc))
                if no.button("취소", key="product_delete_cancel", use_container_width=True):
                    st.session_state.pop("product_delete_target", None)
                    st.rerun()
        else:
            st.button("전략 보관함 관리", key="product_manage_library", on_click=go, args=("home",))
        st.markdown(f"**현재 선택:** {_label(active)}")
        st.caption(f"최소 편입 비중 {active.get('min_weight_pct',0.):.2f}% · 0%는 필터 미사용")
        if not compact and active.get("explanation"):
            st.write(active["explanation"])
        with st.expander("수식 및 버전 정보"):
            st.code(active["formula"], language="text")
            st.caption("로컬 저장 · Git 비공개")
        if st.session_state.get("product_notice"):
            st.info(st.session_state.pop("product_notice"))
    return active


def _home(project, first, last):
    st.title("개미구조대")
    st.markdown("#### 내 투자 기준으로, 근거 있는 포트폴리오를")
    st.caption("전략을 한 번 만들어 두고, 필요한 작업만 실행하세요. 기본 전략으로 바로 시작할 수도 있습니다.")
    if first is not None and last is not None:
        st.caption(f"보유 리포트: {first} ~ {last} · 계산 시 거래일 및 시세 확인")
    else:
        st.warning("리포트 데이터가 준비되지 않았습니다. 전략 설계와 AI 연결 설정은 사용할 수 있습니다.")
    _library(project)
    st.markdown("#### 무엇을 하고 싶으세요?")
    for col, page in zip(st.columns(3), ("design", "research", "portfolio")):
        question, desc, button = TASKS[page]
        with col:
            with st.container(border=True):
                st.subheader(PAGES[page])
                st.markdown(f"**{question}**")
                st.write(desc)
                st.button(button, key="product_home_"+page, on_click=go, args=(page,),
                          type="primary" if page=="portfolio" else "secondary", use_container_width=True)
    st.divider()
    st.markdown("#### AI를 연결하면 더 자세한 분석을 받을 수 있어요")
    st.write("Codex 또는 Claude를 연결해 투자 성향에 맞는 전략 제안과 독립 검증을 거친 종목 선정 이유를 확인하세요.")
    _connection_link("product_home_connect")
    st.markdown("#### 투자 데이터 상태")
    data_status(project)
    st.button("데이터 갱신 설정", key="product_home_reports", on_click=go, args=("connection",))


def render(project, first, last, eng, jobs, connected_agents, display_agent, *, threads, fee, fetch, page="home", get_llm_status=None):
    if page == "home":
        _home(project, first, last)
        return
    # Heading above the strategy picker makes the destination unambiguous.
    st.caption("개미구조대 / " + PAGES[page])
    active = _library(project, compact=True)
    config = dict(K=eng.FIXED_K, seed=eng.FIXED_SEED, threads=int(threads), fetch=bool(fetch))
    if page == "design":
        _design(project, active, connected_agents, display_agent)
    elif page in ("portfolio", "research"):
        if first is None or last is None:
            st.error("리포트 데이터를 읽을 수 없어 계산할 수 없습니다. 설정 또는 설치 상태를 확인하세요.")
            return
        if page == "portfolio":
            day = min(dt.date.today(), last + dt.timedelta(days=1))
            while day.weekday() >= 5:
                day -= dt.timedelta(days=1)
            _portfolio(project, active, day, config, eng, jobs, connected_agents, display_agent)
        else:
            _research(project, active, first, last, {**config, "fee_bps_side":float(fee)}, jobs)


def _snapshot_notice(project,used_version):
    from kr_report_snapshot import current
    @st.fragment(run_every="5s")
    def show():
        try:
            snap=current(project)
            if snap and snap["version"]!=used_version:
                st.info("새 검증 데이터가 준비되었습니다. 현재 결과는 이전 버전입니다. 최신 데이터로 다시 계산할 수 있습니다.")
        except (OSError,ValueError,KeyError):
            st.warning("최신 리포트 데이터 상태를 확인하지 못했습니다.")
    show()


def data_status(project):
    cfg=report_auto.config(project)
    st.caption("자동 갱신: "+{"off":"꺼짐","pdf":"PDF만","ai":"AI 구조화 허용"}[cfg["mode"]])
    @st.fragment(run_every="5s")
    def show():
        from kr_report_snapshot import current
        try:
            snap=current(project)
            if snap:
                st.caption(f"검증된 리포트: {snap['latest_report_date']} · {snap['version'][:12]}")
        except (OSError,ValueError,KeyError):
            st.warning("리포트 상태 확인 실패")
        state=report_auto.latest(project)
        if report_auto.running(state):
            st.info("신규 리포트 백그라운드 처리 중 · "+{"planning":"범위 확인","download":"PDF 수집","extract":"AI 구조화","validate_publish":"검증 및 반영"}.get(state.get("stage"),"시작 대기"))
        elif state.get("status")=="failed":
            st.warning("최근 자동 갱신 실패 · 기존 검증 데이터로 계산합니다. 설정에서 수동 점검할 수 있습니다.")
        elif state.get("status")=="completed":
            st.caption(f"최근 확인 범위 ~ {state.get('until')} · "+("신규 검증 데이터 반영" if state.get("snapshot_changed") else "기존 수치 유지"))
        elif state.get("job_id") and state.get("status","queued") in ("running","queued"):
            st.warning("이전 갱신 작업이 종료 상태를 남기지 못했습니다. 자동 제한 이후 재시도하거나 수동 점검할 수 있습니다.")
    show()


def data_settings(project,active,last,eng,connected_agents,display_agent,get_llm_status,settings):
    st.divider()
    st.subheader("자동 리포트 데이터 관리")
    cfg=report_auto.config(project)
    modes={"off":"자동 갱신 끄기","pdf":"필요할 때 PDF만 수집","ai":"필요할 때 PDF 수집 및 AI 구조화 허용"}
    with st.form("auto_report_settings"):
        mode=st.radio("자동 갱신 방식",list(modes),index=list(modes).index(cfg["mode"]),format_func=modes.get)
        backend=st.selectbox("자동 구조화 AI",["codex","claude"],index=["codex","claude"].index(cfg["backend"]),format_func=str.title)
        limit=st.number_input("1회 구조화 최대 건수",1,300,cfg["limit"])
        tokens=st.number_input("Codex 완료 호출 토큰 중단 기준",10000,2000000,cfg["max_tokens"],step=10000)
        cost=st.number_input("Claude 완료 호출 환산 비용 중단 기준 (USD)",.1,100.,float(cfg["max_cost"]),step=.5)
        st.caption("기본은 꺼짐입니다. AI 허용은 선택한 CLI 사용량·요금이 발생할 수 있습니다. 미연결이면 PDF만 수집하고 기존 수치를 사용합니다. 자동 실행은 24시간에 1회 제한하며, 이 한도는 실제 요금 하드 캡이 아닙니다. 설정 변경은 다음 작업부터 적용됩니다.")
        if st.form_submit_button("자동 갱신 설정 저장"):
            report_auto.save_config(project,dict(mode=mode,backend=backend,limit=int(limit),max_tokens=int(tokens),max_cost=float(cost)))
            st.success("설정 저장 완료")
    data_status(project)
    st.caption("REPORT 계산 요청 시 직전 5개 KRX 거래일 범위를 확인합니다. 최근 유효 목표가가 없으면 기존 90일 컨센서스를 사용합니다. 현재 계산은 완료된 데이터 버전으로 진행하며 새 리포트 처리 때문에 기다리지 않습니다.")
    if st.checkbox("수동 리포트 수집 및 문제 해결",key="product_show_manual_reports"):
        if last is None:
            st.info("기본 리포트 데이터가 필요합니다.")
        else:
            from kr_product_collection_web import render as collection
            collection(project,active,last,eng,connected_agents,display_agent,get_llm_status,settings)
