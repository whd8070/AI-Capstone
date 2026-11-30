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
from kr_formula_diag import DEFAULT_FORMULA

st.set_page_config(page_title='개미구조대', page_icon='📈', layout='wide')
PROJECT = Path(__file__).resolve().parent

from kr_product_web import PAGES, connection_page, remember_inputs, render
remember_inputs()
if st.session_state.pop("product_go_home", False):
    st.session_state["app_page"] = "home"
with st.sidebar:
    st.title("개미구조대")
    page = st.radio("메뉴", list(PAGES), format_func=PAGES.get, key="app_page",
                    label_visibility="collapsed")
    st.divider()
    st.caption("원하는 작업만 실행할 수 있습니다.")
    st.caption("AI 로그인은 AI 연결 설정에서 관리하세요.")
from kr_report_collection import codex_status, claude_status, collection_plan
from kr_cli_onboarding import launch_terminal, onboarding_hint
import os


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



if page == "connection":
    connection_page(PROJECT, get_llm_status)
    st.stop()

# Product and advanced calculations use the same frozen engine settings.
pair, report = .5, .5
k, seed = eng.FIXED_K, eng.FIXED_SEED
for setting, default in (("shared_threads", 4), ("shared_fee", 20.), ("shared_fetch", True)):
    if setting not in st.session_state:
        st.session_state[setting] = default
    else:
        st.session_state[setting] = st.session_state[setting]
if page == "advanced":
    st.title("KR MOM + PAIR + REPORT")
    st.caption("고급 분석 · 동결 STABLE · 44종목 · BL/CVaR · 20개 슬리브")
    with st.sidebar:
        st.subheader("신호 결합 수식")
        # 결합 방식은 수식 하나로만 정한다. 처음에는 기본 수식(기존 PAIR 0.5 · REPORT 0.5와 같은 결과).
        custom_formula = st.session_state.get('kr_formula')
        formula = custom_formula or DEFAULT_FORMULA
        st.code(formula, language='text')
        if custom_formula:
            st.caption('성향 조사 탭에서 확정한 수식입니다.')
            if st.button('기본 수식으로 되돌리기', key='formula_clear'):
                with trace.Trace('formula_reset', {'previous_formula': trace.formula(custom_formula)}) as tr:
                    st.session_state.pop('kr_formula', None)
                    st.session_state.pop('kr_report_portfolio', None)
                    tr.finish('completed', {'formula': trace.formula(DEFAULT_FORMULA), 'portfolio': trace.prior_portfolio(st.session_state)})
                st.rerun()
        else:
            st.caption("기본 수식입니다. '결합 수식 제안' 탭에서 성향에 맞는 수식으로 바꿀 수 있습니다.")
        st.caption('mom=모멘텀, pair=모델 전망, report=리포트 순위 신호. 수식은 위험 최적화 전 순위 신호에만 적용되고 '
                   '투자비중을 직접 정하지 않습니다. 반영 전 비교 기준은 MOM·PAIR 5:5로 고정입니다.')
        st.divider()
        st.caption(f"추론 설정 고정: K={k}, 시드={seed}")
        threads = st.number_input("CPU 스레드", min_value=1, max_value=32, step=1, key="shared_threads")
        fee = st.number_input("편도 수수료 (bp)", min_value=0., max_value=500., step=1., key="shared_fee")
        fetch = st.checkbox("원격 시세 자동 다운로드/갱신", key="shared_fetch")
        st.caption("상태 저장: diffusion/results/kr_report_dashboard/ · 요청 기록: logs/trace.jsonl")
else:
    threads, fee, fetch = (st.session_state[x] for x in ("shared_threads", "shared_fee", "shared_fetch"))
    if page in ("portfolio", "research"):
        with st.sidebar.expander("계산 설정"):
            threads = st.number_input("CPU 스레드", min_value=1, max_value=32, step=1, key="shared_threads")
            fetch = st.checkbox("원격 시세 자동 다운로드/갱신", key="shared_fetch")
            if page == "research":
                fee = st.number_input("편도 수수료 (bp)", min_value=0., max_value=500., step=1., key="shared_fee")

# Strategy management and CLI setup must not require market/consensus data.
first = last = None
if page != "design":
    try:
        consensus = eng.load_consensus(PROJECT)
        last = consensus["date"].max()
        first = consensus["date"].min()
        if pd.isna(first) or pd.isna(last):
            raise ValueError("유효 컨센서스 날짜 없음")
        if page == "advanced":
            st.info(f"컨센서스 {first.date()} ~ {last.date()} · {len(consensus):,}행. 매수일 당일 및 이후 리포트 제외.")
    except Exception as err:
        first = last = None
        if page == "advanced":
            st.error(f"리포트 파일을 읽지 못했습니다: {err}")
            st.stop()
if page != "advanced":
    render(PROJECT, first.date() if first is not None else None, last.date() if last is not None else None,
           eng, jobs, connected_agents, display_agent, threads=threads, fee=fee, fetch=fetch, page=page)
    st.stop()

bt, portfolio, refresh_tab, formula_tab = st.tabs(['기간 백테스트', '특정 매수일 포트폴리오', '리포트 신규 수집 (선택)',
                                                    '결합 수식 제안 (성향 조사)'])

with bt:
    st.subheader('REPORT 공개 이후 20슬리브 성과 비교')
    c1,c2,c3 = st.columns([1,1,1])
    start = c1.date_input('시작 신호일', value=first.date(), max_value=dt.date.today(), key='bt_start')
    end = c2.date_input('종료 평가일', value=min(last.date(),dt.date.today()),
                        max_value=dt.date.today(), key='bt_end')
    smoke = c3.checkbox('처음 5개 신호만 점검 (정식 백테스트 아님)', value=False)
    st.caption('시작 신호일 종가로 첫 신호 → 다음 거래일 시가에 첫 슬리브 체결. '
               '지정 기간에 리포트 보유 종목이 2개 미만이면 REPORT 순위화가 불가능해 중단합니다.')
    if st.button('백테스트 실행 (별도 프로세스)', type='primary', key='bt_run'):
        with trace.Trace('backtest', {'start': str(start), 'end': str(end), 'formula': trace.formula(formula), 'K': int(k), 'seed': int(seed), 'threads': int(threads), 'fee_bps_side': fee, 'fetch': fetch, 'max_signals': 5 if smoke else None}, model='stable') as tr:
            try:
                jobdir, launched = jobs.submit(PROJECT,dict(
                    start=str(start),end=str(end),pair_share=pair,report_share=report,
                    K=int(k),seed=int(seed),batch=128,threads=int(threads),sleeves=20,
                    fee_bps_side=fee,fetch=fetch,max_signals=5 if smoke else None,
                    formula=formula), trace_envelope=tr.record)
                if launched:
                    tr.defer()
                else:
                    tr.finish('duplicate', {'launched': False})
                st.session_state['kr_report_job'] = str(jobdir)
                if launched:
                    st.success(f'새 백테스트 시작: {jobdir}')
                else:
                    st.info('같은 설정의 백테스트가 이미 실행 중입니다.')
            except Exception as exc:
                tr.finish('error', error=exc)
                st.exception(exc)

    all_jobs = sorted([p for p in jobs.jobs_root(PROJECT).iterdir() if p.is_dir()],
                      key=lambda p:p.stat().st_mtime,reverse=True)
    if all_jobs:
        preferred = st.session_state.get('kr_report_job')
        values=[str(p) for p in all_jobs]
        current=values.index(preferred) if preferred in values else 0
        picked=st.selectbox('이전/진행 중인 작업', options=values, index=current,
                            format_func=lambda x:Path(x).name)
        st.session_state['kr_report_job']=picked

        @st.fragment(run_every='5s')
        def show_job(jobdir):
            jobdir=Path(jobdir)
            state=jobs.status(jobdir)
            req=jobdir/'request.json'
            if req.exists():
                conf=json.loads(req.read_text(encoding='utf-8'))
                st.caption(f'요청: 시작={conf.get("start")}, 종료={conf.get("end")}, '
                           f'K={conf.get("K")}, seed={conf.get("seed")} · '
                           + (f'수식=`{conf.get("formula")}`' if conf.get('formula') else
                              f'PAIR={conf.get("pair_share")}, REPORT={conf.get("report_share")} (수식 도입 전 작업)'))
            phase=state.get('status')
            if phase in ('running','queued'):
                st.info(f'별도 프로세스 실행 중 · PID {state.get("pid")} · {state.get("step","")}')
                n=state.get('total')
                if n:
                    st.progress(min(1.0,state.get('progress',0)/n))
                elif not list(jobs.active_jobs(PROJECT)):
                    st.warning('실행 프로세스를 찾을 수 없습니다. 로그를 확인하고 재실행할 수 있습니다.')
                else:
                    st.caption('첫 신호 계산 전이거나 원격 시세 다운로드 중입니다.')
            elif phase=='failed':
                st.error(state.get('error','실패'))
                with st.expander('오류 상세'):
                    st.code(state.get('traceback',''))
            elif phase=='done':
                path=Path(state['result_path'])
                metrics=json.loads((path/'metrics.json').read_text(encoding='utf-8'))
                m0,m1=metrics['before'],metrics['after']
                nav0=pd.read_csv(path/'nav_before.csv',index_col=0,parse_dates=True)['nav']
                nav1=pd.read_csv(path/'nav_after.csv',index_col=0,parse_dates=True)['nav']
                st.success(f'계산 완료 · {path}')
                requested_end=m1.get('requested_end_date')
                effective_end=m1.get('effective_end_date')
                if requested_end and effective_end and requested_end != effective_end:
                    st.info(f'주말 종료일 {requested_end} → 직전 평일 {effective_end}로 조정 (실제 관측 세션 검증 완료)')
                st.caption(f"실제 평가 범위: {m1.get('first_signal_date','-')} ~ {m1.get('last_mark_date','-')}")
                nav=pd.concat([nav0.rename('MOM+PAIR'),nav1.rename('MOM+PAIR+REPORT')],axis=1)
                st.line_chart(nav,use_container_width=True)
                fields=[('누적 수익률','total_return'),('연환산 수익률','annualized_return'),
                        ('샤프 비율','sharpe'),('MDD','max_drawdown'),
                        ('연환산 변동성','annual_volatility'),('총 거래비용','total_fees')]
                rows=[]
                for label,key in fields:
                    def fmt(x):
                        if x is None:return 'N/A'
                        return f'{x:.3f}' if key=='sharpe' else f'{x:.6f} NAV' if key=='total_fees' else f'{x*100:.2f}%'
                    rows.append({'지표':label,'MOM+PAIR':fmt(m0.get(key)),
                                 'REPORT 반영':fmt(m1.get(key))})
                st.dataframe(pd.DataFrame(rows),hide_index=True,use_container_width=True)
                st.caption('샤프: 무위험수익률 0 · 252거래일 연환산 · 편도 수수료 반영 · 슬리피지/세금 미반영')
                frame=pd.read_csv(path/'daily_rank_weights.csv',dtype={'stock_code':str})
                st.subheader('날짜별 순위·비중 변화')
                st.dataframe(frame,hide_index=True,use_container_width=True)
                st.download_button('전체 날짜별 순위·비중 CSV',data=(path/'daily_rank_weights.csv').read_bytes(),
                                   file_name='kr_report_backtest_rank_weights.csv',mime='text/csv')
            else:
                st.warning(f'작업 상태를 읽지 못했습니다: {phase}')
            with st.expander('로컬 백테스트 로그 (최근 30줄)'):
                logfile=jobdir/'worker.log'
                if logfile.exists():
                    tail='\n'.join(logfile.read_text(encoding='utf-8',errors='replace').splitlines()[-30:])
                    st.code(tail)
        show_job(picked)

with portfolio:
    st.subheader('과거 매수일 선택 → 직전 종가 기준 추론 → 다음 시가 목표비중')
    buy_date = st.date_input('매수일 (실제 KRX 거래일, 과거)',
                             value=min(last.date(),dt.date.today()),
                             max_value=dt.date.today(), key='buy_day')
    available_explain = ['local'] + connected_agents()
    explanation_agent = st.selectbox(
        '포트폴리오 설명 방식', options=available_explain,
        format_func=display_agent, key='portfolio_explain_agent')
    if explanation_agent != 'local':
        st.caption('먼저 수치 포트폴리오와 로컬 설명을 표시합니다. '
                   '이후 별도 버튼으로 선택한 CLI 설명·독립 검증을 수행합니다. '
                   'AI 재설명은 STABLE 추론·위험 최적화를 다시 실행하지 않습니다.')
    elif len(available_explain) == 1:
        st.caption('연결된 Claude/Codex CLI가 없어 로컬 해설을 표시합니다. '
                   '3번째 페이지에서 CLI 설치·로그인을 확인할 수 있습니다.')
    st.info('표시되는 목표비중은 **해당 매수일에 신규 투입/교체할 1개 슬리브 내부의 비중**입니다. 기존 19개 슬리브를 포함한 전체 계좌 보유비중이 아닙니다.')
    st.caption('이 페이지의 날짜는 신호 생성일이 아니라 매수일입니다. '
               '시세 캘린더에서 전 거래일을 찾아 해당 종가까지만 순위를 계산합니다.')
    if st.button('포트폴리오 생성 (수치 먼저 표시)', type='primary', key='portfolio_run'):
        with trace.Trace('portfolio_generate', {'buy_date': str(buy_date), 'formula': trace.formula(formula), 'K': int(k), 'seed': int(seed), 'threads': int(threads), 'fetch': fetch, 'previous_portfolio': trace.prior_portfolio(st.session_state)}, model='stable') as tr:
            with st.status('포트폴리오 계산 시작', expanded=True) as status:
                stage = st.empty()
                try:
                    st.session_state['kr_report_portfolio'] = eng.portfolio_for_buy_date(
                        PROJECT, buy_date, pair_share=pair, report_share=report,
                        K=int(k), seed=int(seed), threads=int(threads), fetch=fetch,
                        agent='local', progress=lambda message: (tr.step('portfolio_progress', trace.text(message)), stage.info(message))[-1], formula=formula)
                    tr.finish('completed', trace.portfolio(st.session_state['kr_report_portfolio']))
                    status.update(label='수치 포트폴리오 준비 완료', state='complete',
                                  expanded=False)
                except Exception as exc:
                    # A failed new request must never display the previous result as current.
                    st.session_state.pop('kr_report_portfolio', None)
                    tr.finish('error', {'remaining_portfolio': trace.prior_portfolio(st.session_state)}, error=exc)
                    status.update(label='포트폴리오 계산 오류 · 현재 결과 없음', state='error')
                    st.exception(exc)
    current_portfolio = st.session_state.get('kr_report_portfolio')
    if current_portfolio is not None and explanation_agent != 'local':
        if st.button('AI 설명 생성·독립 검증 (모델 추론 재실행 없음)',
                     key='portfolio_ai_explain'):
            with trace.Trace('portfolio_ai_explain', {'portfolio': trace.portfolio(current_portfolio), 'backend': explanation_agent}, model=explanation_agent, prompt_version={'explanation': trace.version('kr_report_engine.py'), 'verification': trace.version('kr_report_verification.py')}) as tr:
                with st.status('선택한 에이전트로 설명 및 검증', expanded=True) as status:
                    progress_line = st.empty()
                    try:
                        updated = eng.regenerate_portfolio_explanation(
                            current_portfolio, explanation_agent,
                            progress=lambda message: (tr.step('explanation_progress', trace.text(message)), progress_line.info(message))[-1])
                        st.session_state['kr_report_portfolio'] = updated
                        tr.finish('completed' if updated.get('agent_used') == explanation_agent else 'fallback', trace.portfolio(updated), error=None if updated.get('agent_used') == explanation_agent else 'AI_EXPLANATION_FALLBACK')
                        if updated.get('agent_used') == explanation_agent:
                            status.update(label='AI 설명·검증 완료', state='complete')
                        else:
                            status.update(label='AI 검증 불합격 · 로컬 설명으로 대체', state='error')
                    except Exception as exc:
                        tr.finish('error', {'remaining_portfolio': trace.prior_portfolio(st.session_state)}, error=exc)
                        status.update(label='AI 설명 처리 실패 · 이전 결과 유지', state='error')
                        st.exception(exc)
    if 'kr_report_portfolio' in st.session_state:
        r=st.session_state['kr_report_portfolio']
        st.success(f'신호일 {r["decision_date"]} 종가 → 매수일 {r["buy_date"]} 시가 · 유효 리포트 {r["report_coverage"]}개 종목')
        st.caption(f'결과 저장: {r["path"]} (사전 비중/순위, 사후 비중/순위, 필요한 컴팩트 리포트, 해설)')
        st.caption('해설 생성: '+display_agent(r.get('agent_used', 'local')))
        elapsed = r.get('stage_seconds')
        if elapsed:
            with st.expander(f"계산 단계별 시간 (총 {elapsed.get('total', 0):.2f}초)"):
                st.dataframe(pd.DataFrame([
                    {'단계': name, '초': f'{seconds:.2f}'}
                    for name, seconds in elapsed.items()
                ]), hide_index=True, use_container_width=True)
        if r.get('agent_warning'):
            st.warning(r['agent_warning'])
        held_only = st.checkbox('실제 편입 종목만 보기 (최종 비중 0% 제외)', value=True,
                                key='portfolio_holdings_only')
        display_rows = eng.display_portfolio_rows(r['comparison'], held_only=held_only)
        st.caption(f"표시 종목 {len(display_rows)}개 / 전체 {len(r['comparison'])}개 · "
                   "비중은 % 단위 소수점 둘째 자리 표시, 변화는 %p 단위입니다. "
                   "표시만 반올림하고 원본 계산/CSV는 정밀도를 유지합니다.")
        st.dataframe(pd.DataFrame(display_rows), hide_index=True, use_container_width=True)
        verification = r.get('verification', {})
        if verification.get('status') == 'PASS':
            st.success(f"독립 검증 승인 · 주장 {verification.get('claim_count', 0)}개 · "
                       f"검증 모델 {verification.get('backend', '-')}")
        elif verification.get('status') == 'LOCAL_RULE_ONLY':
            st.info('로컬 설명: 구조·표시 규칙만 검사했습니다. 독립 LLM 의미 검증은 수행하지 않았습니다.')
        else:
            st.warning('설명 검증 상태를 확인하지 못했습니다. 저장된 검증 결과를 확인하세요.')
        raw_portfolio_df = pd.DataFrame(r['comparison']).sort_values('after_weight', ascending=False)
        st.download_button('최종·기존 포트폴리오 CSV',
                           data=raw_portfolio_df.to_csv(index=False).encode('utf-8-sig'),
                           file_name=f'portfolio_{r["buy_date"]}.csv',mime='text/csv')
        st.subheader('동결 모델 O 생성 시나리오 (20거래일)')
        view=[]
        for label, key in [('REPORT 전','scenario_before'),('REPORT 후','scenario_after')]:
            s=r[key]
            view.append({'구분':label,
                         '생성 평균':f"{s['mean_20d']*100:+.2f}%",
                         '중앙값':f"{s['median_20d']*100:+.2f}%",
                         '5% 분위':f"{s['q05_20d']*100:+.2f}%",
                         '음수 시나리오 비율':f"{s['simulated_loss_frequency']*100:.2f}%"})
        st.dataframe(pd.DataFrame(view),hide_index=True,use_container_width=True)
        st.caption('O 모델이 생성한 20영업일 시나리오의 경험적 통계입니다. 확률 보정·수익 예측력을 검증한 투자 전망은 아닙니다.')
        st.subheader('투자비중 변화 근거 및 모델 시나리오 해석')
        with st.expander('실제 편입 종목별 상대 순위·비중 근거', expanded=False):
            items = r.get('analysis_facts', {}).get('holdings', [])
            if items:
                audit_rows = []
                for item in items:
                    audit_rows.append({
                        '기업': item['company'],
                        '원래 순위': item['rank_before'],
                        '최종 순위': item['rank_after'],
                        'REPORT 점수': item['report_rank_score'],
                        '최종 비중': item['weight_after_pct'],
                        '추월': item['passed_peers_count'],
                        '역전당함': item['passed_by_peers_count'],
                        '리포트': '있음' if item['report_available'] else '없음',
                    })
                st.dataframe(pd.DataFrame(audit_rows), hide_index=True, use_container_width=True)
                st.caption('추월은 상대 점수 역전이며 비중 변화의 인과적 기여도를 뜻하지 않습니다.')
        st.markdown(r['explanation'])
        if r.get('verification'):
            with st.expander('설명 검증 상세 (주장별 판정·근거)'):
                st.json(r['verification'], expanded=False)
        st.download_button('설명 TXT',data=r['explanation'].encode('utf-8'),
                           file_name=f'explanation_{r["buy_date"]}.txt')
        with st.expander('분석에 실제 사용한 컴팩트 리포트'):
            st.json(r['compact'],expanded=False)

with refresh_tab:
    st.subheader('신규 증권사 리포트 수집 · LLM 구조화')
    if st.session_state.get('collection_notice'):
        st.success(st.session_state.pop('collection_notice'))
    st.caption('① 로컬 CLI 로그인 확인 → ② 구조화 엔진 선택 → ③ PDF 수집 및 검증 '
               '→ ④ 컨센서스 반영 → ⑤ 선택적 포트폴리오 계산')
    st.info('새 리포트 구조화는 선택한 Claude/Codex CLI로 실행합니다. '
            '포트폴리오 설명에도 연결된 CLI를 선택할 수 있습니다. '
            '투자비중은 기존 STABLE·BL/CVaR 엔진이 계산합니다.')

    st.markdown('#### 1. AI 모델 연결하기')
    st.caption('설치되지 않은 사용자도 여기서 시작할 수 있습니다. 로컬 Windows PC에서만 '
               '설치·로그인 창을 열 수 있으며, 인증은 공식 CLI의 터미널/브라우저에서 직접 진행합니다. '
               '웹은 비밀번호·로그인 토큰을 받지 않습니다.')
    if st.button('연결 상태 다시 확인', key='llm_recheck'):
        get_llm_status.clear()
        st.rerun()
    states = get_llm_status()
    cols = st.columns(2)
    for i, key in enumerate(('codex', 'claude')):
        state = states[key]
        name = 'Codex' if key == 'codex' else 'Claude'
        with cols[i]:
            st.markdown('**' + name + ' CLI**')
            if state.get('ready'):
                st.success('연결 완료 · 사용 가능')
                st.caption('실행 파일: ' + state.get('executable', '확인됨'))
            else:
                st.warning(state.get('message','CLI 상태 미확인'))
            st.caption(onboarding_hint(key, state))
            if os.name == 'nt':
                if not state.get('ready') and st.button(
                        name + ' 설치 창 열기', key='install_' + key,
                        disabled=state.get('state') == 'not_logged_in'):
                    try:
                        st.info(launch_terminal(key, 'install', PROJECT))
                    except Exception as exc:
                        st.error(f'설치 창을 열지 못했습니다: {exc}')
                if not state.get('ready') and st.button(
                        name + ' 로그인 창 열기', key='login_' + key,
                        disabled=state.get('state') == 'not_installed'):
                    try:
                        st.info(launch_terminal(key, 'login', PROJECT))
                    except Exception as exc:
                        st.error(f'로그인 창을 열지 못했습니다: {exc}')
            else:
                st.caption('macOS/Linux에서는 터미널에서 설치 및 로그인을 진행하세요.')

    if not any(item.get('ready') for item in states.values()):
        st.info('연결된 AI 모델이 없어도 PDF만 다운로드하거나 2페이지에서 로컬 설명을 '
                '실행할 수 있습니다. AI 구조화·AI 설명은 연결 후 활성화됩니다.')
    st.caption('설치·로그인 창에서 절차를 완료한 뒤 **연결 상태 다시 확인**을 누르세요. '
               'Codex/Claude 연결 상태는 2페이지의 설명 모델 선택에도 반영됩니다.')
    connected = [key for key in ('codex','claude') if states[key].get('ready')]
    backend = st.selectbox('신규 리포트를 구조화할 LLM', options=connected,
                           format_func=lambda k: 'Codex (연결됨)' if k == 'codex'
                           else 'Claude (연결됨)',
                           placeholder='연결된 CLI 없음', disabled=not connected,
                           key='extract_backend')
    with st.expander('터미널 수동 설치·로그인 / 문제 해결', expanded=False):
        st.markdown('**Windows에서 설치 버튼이 열리지 않거나 서버가 다른 PC에서 실행 중이면** '
                    '서버가 설치된 컴퓨터의 터미널에서 직접 실행해야 합니다.')
        st.markdown('**Codex (Windows, 공식 독립 실행 CLI):**')
        st.code('irm https://chatgpt.com/codex/install.ps1 | iex\ncodex login\ncodex login status',
                language='powershell')
        st.markdown('**Claude (Windows, 공식 CLI):**')
        st.code('winget install --id Anthropic.ClaudeCode --exact\nclaude auth login\nclaude auth status',
                language='powershell')
        st.markdown('**macOS:**')
        st.code('npm install -g @openai/codex\ncodex login\n# Claude: bash ./setup_claude_mac.sh\nclaude auth login',
                language='bash')
        st.caption('VS Code 확장의 로그인과 CLI 로그인은 별개일 수 있습니다. '
                   '연결이 계속 실패하면 터미널에서 codex login status 또는 '
                   'claude auth status를 확인한 뒤 웹을 재시작하세요.')

    st.divider()
    until = st.date_input('리포트 수집 마감일 (이 날짜까지 공개분)',
                          value=min(dt.date.today(), last.date() + dt.timedelta(days=1)),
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
            '위의 연결 상태를 확인하고 Claude 또는 Codex를 다시 선택하세요.')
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
        with trace.Trace('report_refresh', {'until': str(until), 'limit': int(limit), 'max_cost': float(cost), 'max_tokens': int(max_tokens), 'extract': extract, 'auto_portfolio': auto_portfolio, 'buy_date': str(buy_for_refresh), 'formula': trace.formula(formula), 'confirmed': confirm}, model=backend if extract else 'none', prompt_version={'collection': trace.version('kr_report_collection.py')}) as tr:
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
                    msg = eng.refresh_collection_to(
                        PROJECT, until, limit=int(limit), max_cost=float(cost),
                        max_tokens=int(max_tokens), download_only=not extract,
                        progress=progress, backend=backend if extract else 'codex')
                    if extract and auto_portfolio:
                        progress('포트폴리오', '시점별 데이터 갱신 · PAIR 추론 · REPORT 결합')
                        new_result = eng.portfolio_for_buy_date(
                            PROJECT, buy_for_refresh, pair_share=pair, report_share=report,
                            K=int(k), seed=int(seed), threads=int(threads), fetch=fetch,
                            agent='local', formula=formula)
                        st.session_state['kr_report_portfolio'] = new_result
                        if explain_on_refresh != 'local':
                            progress('설명 에이전트', '수치 계산 완료 · 설명과 독립 검증 호출 중')
                            new_result = eng.regenerate_portfolio_explanation(
                                new_result, explain_on_refresh,
                                progress=lambda msg: progress('검증', msg))
                            st.session_state['kr_report_portfolio'] = new_result
                        st.session_state['refresh_portfolio_buy'] = str(new_result['buy_date'])
                        msg += f" · 포트폴리오 생성 완료: {new_result['path']}"
                    status_box.update(label='리포트 처리 완료', state='complete', expanded=False)
                    st.session_state['collection_notice'] = msg
                    get_llm_status.clear()
                    tr.finish('completed', {'message': trace.text(msg), 'portfolio': trace.portfolio(new_result) if extract and auto_portfolio else None})
                    st.rerun()
                except Exception as exc:
                    tr.finish('error', {'remaining_portfolio': trace.prior_portfolio(st.session_state)}, error=exc)
                    status_box.update(label='수집·구조화·포트폴리오 단계 오류', state='error', expanded=True)
                    st.error(str(exc))
                    st.caption('이미 받은 PDF와 추출 결과는 로컬에 남습니다. 완료 건은 재실행 시 건너뛰며 '
                               '검증되지 않은 부분 수집 결과는 컨센서스로 반영하지 않습니다.')

    # A successful one-click refresh also shows the result in this tab.
    latest_buy = st.session_state.get('refresh_portfolio_buy')
    latest_port = st.session_state.get('kr_report_portfolio')
    if latest_buy and latest_port and str(latest_port.get('buy_date')) == latest_buy:
        st.divider()
        st.subheader(f'리포트 반영 포트폴리오 · 매수일 {latest_buy}')
        st.caption('직전 거래일 종가 신호 → 선택한 매수일 시가 신규 1슬리브 목표비중. '
                   '선택한 LLM은 근거 구조화 담당, 투자비중은 STABLE + BL/CVaR 엔진이 계산합니다.')
        refresh_held = st.checkbox('실제 편입 종목만 보기 (최종 비중 0% 제외)', value=True,
                                   key='refresh_holdings_only')
        st.dataframe(pd.DataFrame(eng.display_portfolio_rows(
            latest_port['comparison'], held_only=refresh_held)),
            hide_index=True, use_container_width=True)
        st.caption('백분율은 소수점 둘째 자리 표시이며 원본 CSV는 계산 정밀도를 유지합니다.')
        port_df = pd.DataFrame(latest_port['comparison']).sort_values('after_weight', ascending=False)
        st.download_button('리포트 반영 포트폴리오 CSV',
                           data=port_df.to_csv(index=False).encode('utf-8-sig'),
                           file_name=f'report_portfolio_{latest_buy}.csv', mime='text/csv')
        if latest_port.get('agent_warning'):
            st.warning(latest_port['agent_warning'])
        with st.expander('투자비중 변화 및 위험 설명'):
            st.caption('해설 생성: '+display_agent(latest_port.get('agent_used', 'local')))
            items = latest_port.get('analysis_facts', {}).get('holdings', [])
            if items:
                st.dataframe(pd.DataFrame([{
                    '기업': x['company'], '원래 순위': x['rank_before'],
                    '최종 순위': x['rank_after'], '최종 비중': x['weight_after_pct'],
                    '추월': x['passed_peers_count'],
                    '리포트': '있음' if x['report_available'] else '없음'
                } for x in items]), hide_index=True, use_container_width=True)
            verification = latest_port.get('verification', {})
            st.caption('설명 검증 상태: ' + verification.get('status', '알 수 없음'))
            st.markdown(latest_port['explanation'])


# ---------------------------------------------------------------------------
# 결합 수식 제안: 성향 조사 → 에이전트 제안 → 코드 검사·점검 → 확정하면 위 두 탭 계산에 적용
with formula_tab:
    import kr_formula
    import kr_formula_agent as fagent
    import kr_formula_diag as fdiag
    from kr_formula_survey import DEFAULT_PROFILE, QUESTIONS

    FLABEL = {'mom': '모멘텀', 'pair': '모델 전망', 'report': '리포트'}

    def md_table(frame):
        cells = frame.astype(str).values.tolist()
        lines = ['| ' + ' | '.join(map(str, frame.columns)) + ' |', '|' + '---|' * len(frame.columns)]
        lines += ['| ' + ' | '.join(row) + ' |' for row in cells]
        st.markdown('\n'.join(lines))

    def show_formula_diag(diag, base):
        st.markdown(f"**수식의 성격** (표본 신호 {diag['date']} 기준, 수익률은 계산하지 않음)")
        rows = [{'항목': f'{FLABEL[v]} 영향 비중', '이 수식': f"{diag['share'][v]:.0%}",
                 '기본 수식': f"{base['share'][v]:.0%}"} for v in kr_formula.VARIABLES]
        rows.append({'항목': '기본 수식과의 순위 유사도', '이 수식': f"{diag['similarity_to_default']:.2f}", '기본 수식': '1.00'})
        rows.append({'항목': '상위 10종목 중 기본 수식과 겹치는 수',
                     '이 수식': str(diag['top10_overlap_with_default']), '기본 수식': '10'})
        md_table(pd.DataFrame(rows))

    st.subheader('성향에 맞는 신호 결합 수식')
    st.caption('버튼으로 성향을 고르면 에이전트가 MOM·PAIR·REPORT를 섞는 수식을 제안합니다. 수식은 코드로 실행되지 않고 '
               '허용된 수학 연산만 계산됩니다. 수식은 종목 순위에만 쓰이고 실제 비중은 기존 위험 최적화가 정합니다.')
    fl, fr = st.columns([1, 1.3], gap='large')
    with fl:
        fprofile = {}
        for q in QUESTIONS:
            labels = dict(q['options'])
            fprofile[q['key']] = st.radio(q['text'], list(labels), format_func=labels.get, horizontal=True,
                                          index=list(labels).index(DEFAULT_PROFILE[q['key']]),
                                          key='formula_q_' + q['key'])
        fnote = st.text_input('추가로 바라는 점 (선택, 에이전트만 참고)', max_chars=300, key='formula_note')
        available_formula_agents = connected_agents()
        formula_backend = st.selectbox('수식 제안 에이전트', available_formula_agents, format_func=display_agent,
                                       key='formula_backend') if available_formula_agents else None
        if st.button('에이전트에게 제안받기', type='primary', disabled=formula_backend is None, key='formula_agent_run'):
            with trace.Trace('formula_proposal', {'profile': fprofile, 'note': trace.text(fnote), 'backend': formula_backend}, model=fagent.MODEL if formula_backend == 'claude' else 'codex', prompt_version=trace.version('kr_formula_prompt.md')) as tr:
                with st.spinner('에이전트가 수식을 제안하고 검사하는 중입니다'):
                    st.session_state['kr_formula_result'] = fagent.propose(fprofile, fnote, backend=formula_backend)
                observed = trace.proposal(st.session_state['kr_formula_result'])
                tr.step('attempts', observed['attempts'])
                tr.step('diagnosis', observed['diag'])
                tr.finish('fallback' if observed['source'] == 'rule' else 'completed_with_issues' if observed['issues'] else 'completed', observed, error='LLM_FALLBACK' if observed['source'] == 'rule' else None)
        if st.button('규칙으로만 만들기 (LLM 없음)', key='formula_rule_run'):
            with trace.Trace('formula_rule', {'profile': fprofile}, model='none') as tr:
                st.session_state['kr_formula_result'] = fagent.rule_based(fprofile)
                observed = trace.proposal(st.session_state['kr_formula_result'])
                tr.step('diagnosis', observed['diag'])
                tr.finish('completed_with_issues' if observed['issues'] else 'completed', observed)
        if not available_formula_agents:
            st.caption('로그인 확인된 Codex 또는 Claude CLI가 없습니다. 리포트 수집 탭에서 연결 상태를 확인하세요. 규칙 기반은 계속 사용할 수 있습니다.')
    with fr:
        fres = st.session_state.get('kr_formula_result')
        if not fres:
            st.info('왼쪽에서 성향을 고르고 버튼을 누르세요.')
        else:
            st.markdown('**제안된 수식 · ' + (f"에이전트 제안 ({fres.get('backend', 'claude')})" if fres['source'] == 'agent' else '규칙 기반(LLM 없음)') + '**')
            st.code(fres['formula'], language='text')
            st.write(fres['explanation'])
            if fres.get('stop_reason'):
                st.info(fres['stop_reason'])
            for issue in fres['issues']:
                st.warning('성향과 어긋나는 점: ' + issue)
            if fres['usage']['calls']:
                st.caption(f"LLM 호출 {fres['usage']['calls']}회 · 토큰 {fres['usage']['tokens']:,}")
            show_formula_diag(fres['diag'], fres['default_diag'])
            if fres['attempts']:
                with st.expander(f"에이전트의 시도 기록 ({len(fres['attempts'])}회)"):
                    for i, a in enumerate(fres['attempts'], 1):
                        st.code(a['formula'], language='text')
                        if a.get('error'):
                            st.error(f'시도 {i} · 검사기 거부: ' + a['error'])
                        elif a['issues']:
                            st.warning(f'시도 {i} · ' + ' / '.join(a['issues']))
                        else:
                            st.success(f'시도 {i} · 검사 통과, 성향과 어긋나는 점 없음')

    st.divider()
    st.markdown('**수식 확정**')
    st.caption(f"변수: {', '.join(kr_formula.VARIABLES)} · 함수: {', '.join(kr_formula.FUNCTIONS)} · "
               '연산: + - * / ** · 비교: > < >= <= · 이 밖의 것은 실행되지 않고 거부됩니다.')
    fstart = (st.session_state.get('kr_formula_result') or {}).get('formula') or formula
    fcustom = st.text_input('적용할 수식 (직접 고칠 수 있음)', value=fstart, max_chars=300, key='formula_custom_' + fstart)
    fc1, fc2 = st.columns(2)
    if fc1.button('검사만 하기', key='formula_check'):
        with trace.Trace('formula_check', {'formula': trace.formula(fcustom)}) as tr:
            try:
                checked = fdiag.diagnose(fcustom)
            except kr_formula.FormulaError as err:
                tr.finish('rejected', {'accepted': False}, error=err)
                st.error(f'거부됨: {err}')
            else:
                tr.step('diagnosis', trace.diagnostic(checked))
                tr.finish('completed', {'accepted': True, 'diag': trace.diagnostic(checked)})
                st.success('검사 통과')
                show_formula_diag(checked, fdiag.diagnose(fdiag.DEFAULT_FORMULA))
    if fc2.button('이 수식을 백테스트·포트폴리오에 적용', type='primary', key='formula_apply'):
        with trace.Trace('formula_apply', {'formula': trace.formula(fcustom), 'previous_formula': trace.formula(formula), 'previous_portfolio': trace.prior_portfolio(st.session_state)}) as tr:
            try:
                checked = fdiag.diagnose(fcustom)          # 검사기를 통과한 수식만 세션에 저장한다
            except kr_formula.FormulaError as err:
                tr.finish('rejected', {'applied': False}, error=err)
                st.error(f'거부됨: {err}')
            else:
                st.session_state['kr_formula'] = fcustom.strip()
                st.session_state.pop('kr_report_portfolio', None)   # 이전 수식으로 만든 화면 결과는 지운다
                tr.step('diagnosis', trace.diagnostic(checked))
                tr.finish('completed', {'applied': True, 'formula': trace.formula(fcustom.strip()), 'remaining_portfolio': trace.prior_portfolio(st.session_state)})
                st.rerun()
    st.info(f'현재 적용 중인 수식: `{formula}`' + ('' if custom_formula else ' (기본 수식)'))
