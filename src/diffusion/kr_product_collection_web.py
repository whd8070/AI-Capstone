"""Report data update page; reuse the established collection and calculation contracts."""
import datetime as dt
import pandas as pd
import streamlit as st
import kr_trace as trace
import kr_product as product
from kr_product_web import go
from kr_report_collection import collection_plan


def render(PROJECT, active, last, eng, connected_agents, display_agent, get_llm_status, settings):
    st.markdown('#### 수동 리포트 데이터 업데이트')
    if st.session_state.get('collection_notice'):
        st.success(st.session_state.pop('collection_notice'))
    st.caption('새 증권사 리포트를 수집하고 분석 가능한 데이터로 변환합니다. PDF만 받으면 투자 신호는 갱신되지 않습니다.')
    st.info('새 리포트 구조화는 선택한 Claude/Codex CLI로 실행합니다. '
            '포트폴리오 설명에도 연결된 CLI를 선택할 수 있습니다. '
            '투자비중은 기존 STABLE·BL/CVaR 엔진이 계산합니다.')

    st.markdown("#### 1. 처리 방식 및 AI 연결")
    connected = connected_agents()
    if not connected:
        st.info("AI를 연결하지 않아도 PDF 다운로드는 가능합니다. 리포트 구조화에는 AI 연결이 필요합니다.")
        st.button("AI 연결 설정", key="reports_connect", on_click=go, args=("connection",))
    backend = st.selectbox("리포트를 분석할 AI", connected, format_func=display_agent,
                           disabled=not connected, key="extract_backend")
    st.markdown('#### 2. 수집 범위')
    until = st.date_input('리포트 수집 마감일 (이 날짜까지 공개분)',
                          value=min(dt.date.today(), last + dt.timedelta(days=1)),
                          max_value=dt.date.today(), key='refresh_date')
    try:
        plan = collection_plan(PROJECT, until)
    except Exception as exc:
        st.error(f'수집 범위를 분석하지 못했습니다: {exc}')
        plan = None
    if plan:
        if plan['can_fetch']:
            st.write(f"**수집 대상:** {plan['start']} ~ {plan['end']} · 고정 유니버스 44종목")
            c1, c2, c3 = st.columns(3)
            c1.metric('이미 다운로드한 PDF', f"{plan['already_downloaded']}건")
            c2.metric('이미 구조화한 리포트', f"{plan['already_extracted']}건")
            c3.metric('구조화 대기', f"{plan['pending_extraction']}건")
            st.caption(plan['note'] + ' 기존 Git 추적 handoff 파일은 변경하지 않고 로컬 오버레이에만 반영합니다.')
        else:
            st.info('기본 컨센서스에 해당 날짜까지의 정보가 있습니다. 새 구간이 없습니다.')

    st.markdown('#### 3. 수집 및 반영')
    mode = st.radio('수집 단계', ['PDF만 다운로드 (LLM 불필요)',
                               'PDF 다운로드 + 선택한 LLM 구조화 + 컨센서스 반영'],
                    key='collection_mode')
    extract = mode.startswith('PDF 다운로드 +')
    if extract:
        limit = st.number_input('이번 실행 구조화 최대 건수', min_value=1, max_value=300, value=30)
        if backend == 'claude':
            cost = st.number_input('Claude 환산비용 중단 기준 (USD)',
                                   min_value=0.1, max_value=100.0, value=2.0, step=0.5)
            max_tokens = 250000
            st.caption('완료한 호출의 환산 비용을 기준으로 다음 작업을 중단합니다. '
                       '실제 청구액·구독 한도에 대한 하드 캡은 아닙니다.')
        else:
            st.caption('Codex의 누적 토큰 상한은 완료 호출 이후 다음 호출 시작을 중단하는 기준입니다. '
                       '실제 계정 한도에 대한 하드 캡은 아닙니다.')
            max_tokens = st.number_input('이번 실행 누적 토큰 상한 (완료 건 기준)',
                                         min_value=10000, max_value=2000000,
                                         value=250000, step=10000)
            cost = 2.0
        auto_portfolio = st.checkbox('구조화 완료 후 해당 매수일 포트폴리오까지 계산',
                                     key='refresh_auto_portfolio', value=False)
        explain_on_refresh = 'local'
        buy_for_refresh = None
        if auto_portfolio:
            available_explain = ['local'] + connected
            idx = available_explain.index(backend) if backend in available_explain else 0
            explain_on_refresh = st.selectbox(
                '완성된 포트폴리오의 설명 방식', options=available_explain,
                index=idx, format_func=display_agent, key='refresh_explain_agent')
            st.caption('리포트 추출 CLI와 포트폴리오 설명 CLI는 각각 선택합니다. '
                       '비중 최적화 계산에는 LLM이 관여하지 않습니다.')
            suggested = min(dt.date.today(), until + dt.timedelta(days=1))
            buy_for_refresh = st.date_input('포트폴리오 매수일 (실제 KRX 거래일)',
                                            value=suggested, max_value=dt.date.today(),
                                            key='codex_refresh_buy_date')
            st.caption('매수일 전 거래일 종가를 기준으로 신호를 생성합니다. '
                       '매수일 당일 리포트는 사용하지 않으며, 이전 리포트만 적용합니다.')
    else:
        limit, cost, max_tokens, auto_portfolio, buy_for_refresh = 1, 1.0, 250000, False, None
        explain_on_refresh = 'local'
        st.caption('이 단계는 원본 PDF·메타데이터를 수집합니다. '
                   '추출과 컨센서스 및 포트폴리오 갱신은 하지 않습니다.')

    confirm = st.checkbox('수집 범위·선택한 CLI 사용량·시점 제한을 확인했습니다',
                          key='refresh_confirm')
    # Keep the action clickable: a disabled button hides exactly which prerequisite failed.
    # Validate ALL conditions again on click, before any download or AI call.
    run_blockers = []
    if plan is None:
        run_blockers.append('리포트 수집 범위 분석이 실패했습니다. 위 오류를 확인하세요.')
    elif not plan.get('can_fetch'):
        run_blockers.append(
            f'수집할 새 날짜가 없습니다 (마감일: {until}). '
            '기본 리포트 데이터의 마지막 날짜보다 늦은 마감일을 선택하세요.')
    if extract and (backend is None or backend not in connected):
        run_blockers.append(
            'LLM 구조화 엔진이 선택되지 않았거나 연결이 해제됐습니다. '
            'AI 연결 설정을 확인하고 Claude 또는 Codex를 다시 선택하세요.')
    if auto_portfolio and (buy_for_refresh is None or buy_for_refresh <= until):
        run_blockers.append(
            f'포트폴리오 매수일({buy_for_refresh})이 수집 마감일({until})보다 늦어야 합니다. '
            '마감일이 오늘이면 자동 포트폴리오 계산을 해제하거나 마감일을 앞당기세요.')
    if not confirm:
        run_blockers.append('아래 실행 확인 체크박스를 선택하세요.')

    if run_blockers:
        st.warning('실행 전 확인할 사항: ' + ' / '.join(run_blockers))
    else:
        st.success('수집 실행 조건 충족 · 선택한 단계 실행 가능')
    if st.button('선택한 단계 실행', type='primary', key='refresh_run'):
        with trace.Trace('report_refresh', {'until': str(until), 'limit': int(limit), 'max_cost': float(cost), 'max_tokens': int(max_tokens), 'extract': extract, 'auto_portfolio': auto_portfolio, 'buy_date': str(buy_for_refresh), **product.identity(active), 'confirmed': confirm}, model=backend if extract else 'none', prompt_version={'collection': trace.version('kr_report_collection.py')}) as tr:
            if run_blockers:
                tr.finish('rejected', {'blockers': [trace.text(x) for x in run_blockers]}, error='PRECONDITION_FAILED')
                st.error('아래 조건이 충족되지 않아 실행하지 않았습니다. '
                         '설정을 수정하고 다시 눌러 주세요.')
                for reason in run_blockers:
                    st.markdown('- ' + reason)
                st.stop()
            with st.status('신규 리포트 처리 중', expanded=True) as status_box:
                event_log = st.empty()
                latest_lines = []
                def progress(stage, message):
                    tr.step('collection_progress', {'stage': stage, 'message': trace.text(message)})
                    latest_lines.append(f'[{stage}] {message}')
                    event_log.code('\n'.join(latest_lines[-18:]), language='text')
                try:
                    import kr_report_snapshot as snapshots
                    before=snapshots.metadata(snapshots.capture(PROJECT,eng.report_files(PROJECT)))
                    tr.step("report_snapshot_before",before)
                    msg = eng.refresh_collection_to(
                        PROJECT, until, limit=int(limit), max_cost=float(cost),
                        max_tokens=int(max_tokens), download_only=not extract,
                        progress=progress, backend=backend if extract else 'codex')
                    after=snapshots.metadata(snapshots.capture(PROJECT,eng.report_files(PROJECT)))
                    tr.step("report_snapshot_after",after)
                    if extract:
                        st.session_state.pop('product_result', None)
                        st.session_state.pop('product_result_key', None)
                    if extract and auto_portfolio:
                        progress('포트폴리오', '시점별 데이터 갱신 · PAIR 추론 · REPORT 결합')
                        local = {}
                        new_result = product.generate(local, active, buy_for_refresh, settings, eng, PROJECT,
                                                      progress=lambda msg: progress('포트폴리오', msg))
                        st.session_state.update(local)
                        st.session_state['product_buy'] = buy_for_refresh
                        if explain_on_refresh != 'local':
                            progress('설명 에이전트', '수치 계산 완료 · 설명과 독립 검증 호출 중')
                            new_result = product.explain(local, active, local['product_result_key'], explain_on_refresh,
                                                         eng, progress=lambda msg: progress('검증', msg))
                            st.session_state.update(local)
                        msg += " · 포트폴리오 생성 완료 (추천 종목·비중 받기에서 확인)"
                    status_box.update(label='리포트 처리 완료', state='complete', expanded=False)
                    st.session_state['collection_notice'] = msg
                    get_llm_status.clear()
                    tr.finish('completed', {'message': trace.text(msg), 'snapshot_before':before, 'snapshot_after':after, 'snapshot_changed': before['version']!=after['version'], 'portfolio': trace.portfolio(new_result) if extract and auto_portfolio else None})
                    st.rerun()
                except Exception as exc:
                    tr.finish('error', {'remaining_portfolio': trace.portfolio(st.session_state.get('product_result'))}, error=exc)
                    status_box.update(label='수집·구조화·포트폴리오 단계 오류', state='error', expanded=True)
                    st.error(str(exc))
                    st.caption('이미 받은 PDF와 추출 결과는 로컬에 남습니다. 완료 건은 재실행 시 건너뛰며 '
                               '검증되지 않은 부분 수집 결과는 컨센서스로 반영하지 않습니다.')


    if st.session_state.get('product_result'):
        st.button("추천 종목·비중 확인", key="reports_open_portfolio", on_click=go, args=("portfolio",))
