# 개미구조대 — 성향 기반 AI 포트폴리오 수식 제안

> 아주대학교 AI 캡스톤디자인 1팀 · 2026-11-17 MVP 제출 · 문의: whd8070@ajou.ac.kr

**교수 평가 일정:** MVP 평가 2026-11-19(목), **최종평가 2026-12-09(수)** (당일 기본 브랜치 기준). [최종 SPEC](docs/SPEC.md) · [Evals 설계](evals/EVAL_DESIGN.md) · [실행 결과](evals/results/) · [최종 제출·면담 안내](docs/FINAL_SUBMISSION.md) · [팀원 승인 기록](docs/reviews/EVAL_APPROVAL.md)

## 1. 서비스와 최종 MVP

투자 수식을 모르는 사용자도 **4개 성향 질문과 선택적 추가 요청**을 입력하면 선택한 Codex/Claude 에이전트로부터 MOM·PAIR·REPORT의 **종목 순위 결합식**과 설명을 제안받을 수 있습니다. 코드가 수식 문법·신호 영향을 검사하고, 문제점이 있으면 최대 3회 재제안을 요청합니다. 연결된 CLI를 사용할 수 없으면 규칙 기반 제안을 선택할 수 있습니다. **사용자가 수식을 검사·확정한 뒤** 포트폴리오와 백테스트에 적용합니다.

| 신호 | 의미 |
|---|---|
| **MOM** | 최근 20거래일 가격 모멘텀의 종목별 순위 |
| **PAIR** | STABLE 확산모델의 동일 초기 노이즈에서 생성한 Full−Macro 차분 신호의 순위 |
| **REPORT** | 투자 시점에 확인 가능한 증권사 목표주가·당시 종가 괴리율의 상대 순위 |

기본 결합식: `0.5*(0.5*mom + 0.5*pair) + 0.5*report` (MOM 25%, PAIR 25%, REPORT 50%). **수식은 투자 비중이 아니라 종목 순위 점수**를 생성하며, 목표 비중은 기존 위험 최적화 코드가 계산합니다. 한국 44종목, 20거래일 생성 경로, 20슬리브 구조를 사용합니다. 실거래·자동 주문 기능은 없습니다.

| 웹 화면 | 기능 |
|---|---|
| **홈 (기본)** | 전략 보관함·버전 선택, 목적별 기능 진입 |
| **과거 투자 성과 확인** | 선택 수식에 따른 NAV·Sharpe·MDD·변동성·종목 비중/순위 비교 |
| **추천 종목·비중 받기** | 신규 1개 슬리브 목표 비중·순위·리포트 근거·시나리오, 로컬/AI 설명 |
| **나만의 전략 만들기** | 4문항·추가 메모 → AI/규칙 수식 제안 → 진단·수정·확정 → 연구·포트폴리오 적용 |
| **설정 · AI 연결 및 데이터** | Codex/Claude 연결, 자동 갱신 허용·사용량 설정, 수동 수집 |

### 제품 홈 사용법

홈의 목적별 카드 또는 사이드바에서 **나만의 전략 만들기**, **과거 투자 성과 확인**, **추천 종목·비중 받기**를 선택합니다. **설정 · AI 연결 및 데이터**에서 Codex/Claude 연결 및 리포트 자동 갱신을 관리합니다. 중복된 기존 화면 대신 하나의 제품 메뉴에서 모든 기능을 제공합니다. 전략 보관함에서 사용할 버전을 불러온 뒤 필요한 작업만 실행합니다. 전략 수정은 새 버전으로 저장하고 복제는 새 전략으로 저장합니다. 전략 이름·수식·성향·메모·설명은 로컬 `src/diffusion/results/kr_report_dashboard/strategies/`에 저장되며 Git에 포함되지 않습니다.

추천 종목·비중 화면에서는 처음부터 AI 분석·독립 검증 영역이 보입니다. 비중 계산 후 분석 버튼이 활성화되며, 검증 승인 설명과 로컬 대체를 구분합니다. AI는 별도 버튼으로 요청하고 모델 추론을 반복하지 않습니다. 날짜/전략/실행 설정이 달라지면 이전 수치를 현재 결과처럼 표시하지 않습니다. 연구는 기존 별도 프로세스를 사용합니다. 기존 모델/시나리오 캐시를 재사용하지만 데이터 최신성을 검증하지 않은 완성 결과 자동 재사용은 하지 않습니다. 신규 제품 홈 실제 브라우저 시연은 [제품 홈 검증표](docs/reviews/PRODUCT_HOME_TEST.md)에 별도로 기록합니다.

## 2. 설치·실행·업데이트

**환경:** Windows 11(64비트 권장) 또는 macOS, Python 3.11(설치 스크립트 지원), 인터넷 연결. 로컬 Streamlit을 CPU로 실행하며 기본 웹 사용에 GPU·Jupyter·Node.js는 필요하지 않습니다. 접속 주소는 **http://127.0.0.1:8501**입니다.

### Windows 11 (PowerShell)

최초 설치와 실행:

```powershell
$bootstrap = Join-Path $env:TEMP 'AI-Capstone-bootstrap.ps1'
Invoke-WebRequest 'https://raw.githubusercontent.com/whd8070/AI-Capstone/main/bootstrap_windows.ps1' -OutFile $bootstrap
powershell.exe -NoProfile -ExecutionPolicy Bypass -File $bootstrap
```

기존 설치에서는 실행 중인 웹을 `Ctrl+C`로 종료한 다음 업데이트하고 실행합니다.

```powershell
cd "$HOME\AI-Capstone"    # 다른 경로에 복제했다면 해당 경로 사용
git status                 # 로컬 수정사항 확인
git branch --show-current  # main 브랜치인지 확인
git pull --ff-only origin main
if ($LASTEXITCODE -eq 0) { .\run_windows.cmd }
```

### macOS (Terminal)

최초 설치와 실행:

```bash
curl -fL https://raw.githubusercontent.com/whd8070/AI-Capstone/main/bootstrap_mac.sh -o /tmp/ai-capstone-bootstrap-mac.sh
bash /tmp/ai-capstone-bootstrap-mac.sh
```

기존 설치 업데이트 및 실행:

```bash
cd "$HOME/AI-Capstone"
git status
git branch --show-current  # main 브랜치인지 확인
git pull --ff-only origin main && bash ./run_mac.sh
```

**주의:** `run_windows.cmd`/`run_mac.sh`는 Git 업데이트를 자동으로 수행하지 않습니다. pull 충돌 시 로컬 변경사항을 보존하고 해결하세요(`git reset --hard` 사용 금지). 의존성 재설정이 필요할 때만 Windows `start_windows.cmd` 또는 macOS `bash ./start_mac.sh`를 사용합니다. macOS 설치 스크립트는 제공하지만 전체 백테스트의 실기기 검증은 별도 확인이 필요합니다.

### 최종평가: 로컬 요청 추적 (LLMOps)

수식 제안(에이전트/규칙), 검사·적용·복원, 포트폴리오 계산, AI 설명·검증, 리포트 처리, 백테스트 실행 요청을 저장소 루트의 `logs/trace.jsonl`에 한 요청당 한 JSON 레코드로 누적합니다. 백테스트는 워커가 완료/실패 때 기록합니다. 강제 종료된 프로세스에는 완료 기록이 남지 않을 수 있습니다. 로그는 제품의 계산 및 판정을 변경하지 않습니다.

기본 모드는 자유 텍스트(추가 메모·설명·오류 메시지 등)를 생략합니다. **실제 개인정보·인증 정보를 입력하지 않는 팀원 평가 시연에만** 다음 설정으로 텍스트 기록을 활성화하십시오. 패턴 마스킹은 이름 등 모든 개인정보의 자동 제거를 보장하지 않습니다.

Windows PowerShell (실행 중 웹을 먼저 종료):

```powershell
cd "$HOME\AI-Capstone" # 실제 복제 위치로 변경
git pull --ff-only origin main
if ($LASTEXITCODE -eq 0) {
    $env:AI_CAPSTONE_TRACE_TEXT = '1'
    .\run_windows.cmd
}
```

macOS: `AI_CAPSTONE_TRACE_TEXT=1 bash ./run_mac.sh`. 시연 후 PowerShell에서 `Remove-Item Env:AI_CAPSTONE_TRACE_TEXT`로 설정을 해제합니다.

시연 후 PowerShell에서 `Get-Content .\logs\trace.jsonl -Tail 5 -Encoding UTF8`로 최근 기록을 확인할 수 있습니다. **공개 저장소의 `logs/trace.jsonl`은 검토한 실제 요청의 축약본입니다.** 기존 로컬 로그는 pull 전에 프로젝트 밖으로 백업하십시오. 로그 파일만 충돌하고 다른 변경이 없다면 웹을 종료한 상태에서 다음 명령으로 백업한 뒤 해당 파일만 복원합니다. 백업에 실패하면 복원하지 않습니다.

```powershell
$backup = "..\trace_backup_$(Get-Date -Format 'yyyyMMdd_HHmmss').jsonl"
Copy-Item .\logs\trace.jsonl $backup -ErrorAction Stop
if (Test-Path -LiteralPath $backup) {
    git restore --source=HEAD --staged --worktree -- logs/trace.jsonl
    if ($LASTEXITCODE -eq 0) { git pull --ff-only origin main }
}
```

 추적 중 추가된 로컬 원문은 이미 추적된 파일에도 누적될 수 있으므로 `git add -A`로 무검토 커밋하지 마십시오. 개인정보·비밀·로컬 경로·권한 없는 원문을 검토하고 정제한 실제 기록만 제출합니다. CLI 기본 모델의 실제 고정 버전을 확인할 수 없는 경우 설정 식별자만 남깁니다. [실사용 증거 및 개선 회차](docs/reviews/FINAL_LLMOPS_EVIDENCE.md) · [위협 모델](docs/ARCHITECTURE.md) · [기준점 및 실행 이력](evals/results/history.csv).

## 3. 평가자용 대표 시연 (전략 만들기 → 추천 종목·비중 → 과거 성과)

| 단계 | 입력·실행 예시 | 기대 결과 | AC |
|---|---|---|---|
| **전략 만들기 성향 제안** | 네 질문 선택, 예: REPORT 신뢰도 **낮음**, 추가 요청 작성 → **전략 제안받기** | 제안 수식·설명·진단·시도 기록, 불일치 시 경고 | AC-12a, AC-12b |
| **전략 만들기 확정** | 수식을 검사한 뒤 **검사 후 내 전략에 저장** | 확정된 수식을 이후 과거 성과·추천 종목·비중에서 사용 | AC-10c, AC-12c |
| **추천 종목·비중 포트폴리오** | 매수일 **2026-11-05**, **데이터 기반 로컬 해설** → **추천 종목 및 비중 계산** | 종목 순위·신규 슬리브 목표 비중·근거·20거래일 시나리오 | AC-04a, AC-05a, AC-12c |
| **과거 성과 백테스트** | 시작 신호일 **2026-10-27**~종료 평가일 **2026-11-04** → **과거 성과 분석 시작** | 완료 후 NAV·Sharpe·MDD·변동성·거래비용·날짜별 CSV | AC-12c |
| **전략 만들기 금지 입력** | 수식에 `report.__class__` 입력 → 검사/적용 | 코드 실행 없이 오류·미적용 | AC-10c |

**Codex/Claude를 연결하지 않은 환경:** 전략 만들기에서 **규칙으로만 만들기 (LLM 없음)**를 선택해 수식 검사·확정·적용을 체험할 수 있습니다. 실제 AI 수식 제안은 선택한 Codex 또는 Claude Code CLI 설치·로그인이 필요합니다. 추천 종목·비중의 로컬 설명은 AI 계정이 필요 없습니다.

**빠른 점검:** 과거 성과의 **빠른 점검 · 처음 5개 신호만 계산 (정식 성과 아님)**으로 동작을 먼저 확인하고, 실제 기간 평가를 위해서는 해당 옵션을 해제하세요. 캐시가 없는 날짜에서는 외부 시세 수집·CPU 모델 추론이 추가되어 시간이 늘어날 수 있습니다.

### 선택 기능

- **AI 설명·검증:** 추천 종목·비중에서 포트폴리오 수치를 만든 뒤 **AI 선정 이유·위험 분석 시작**을 실행합니다(Claude/Codex CLI 로그인 필요). 선정 이유·리포트 근거·비중 결정·위험관리·불확실성의 5영역과 검증 상태를 보여주며, 실패하면 로컬 설명으로 대체합니다.
- **새 리포트 반영:** 설정의 수동 리포트 수집에서 **PDF 다운로드 + 선택한 LLM 구조화 + 컨센서스 반영**을 완료한 다음 추천 종목·비중에서 재계산합니다. **PDF만 다운로드**하면 REPORT 점수는 갱신되지 않습니다. 기본 리포트 컨센서스는 2026-11-04까지의 자료를 포함합니다.

**해석 제한:** 매수일 당일·미래의 리포트는 사용하지 않습니다. 유효 리포트가 부족하면 REPORT 계산이 중단될 수 있습니다. 추천 종목·비중의 목표 비중은 **새로 편입하는 1개 슬리브 내부 비중**으로 전체 20슬리브 계좌의 비중은 아닙니다. 리포트 목표주가·생성 시나리오·백테스트 수익은 실현 수익을 보장하지 않습니다.

## 4. 교수 평가 제출 산출물

| 평가 항목 | 제출 위치 | 확인할 내용 |
|---|---|---|
| **MVP 구현·실행** | [SPEC](docs/SPEC.md), 본 README, [웹 구현](src/diffusion/kr_report_web.py) | 최종 범위·AC, 설치·실행, 입력과 기대 결과 |
| **결정적 검증** | [골든 YAML](tests/harness/golden_cases.yaml), [설명 하니스](tests/test_verification_golden.py), [수식 하니스](tests/test_formula_golden.py) | 설명 12건 + 수식 제안 14건 |
| **결함 주입** | [설명 기록](docs/prompts/delegation_verification_golden.md), [수식 기록](docs/prompts/delegation_formula_golden.md), [러너 변이 테스트](tests/test_evals_runner_mutation.py) | 의도적 오류의 검출·복원 |
| **Evals 설계·데이터** | [설계서](evals/EVAL_DESIGN.md), [통합 회귀·공격 50건](evals/evalset.jsonl), [수식 24건](evals/formula_evalset.jsonl) | AC별 지표·계산 방법·합격선·범주 |
| **Evals 실행 결과** | [통합 러너](evals/run_evals.py), [수식 러너](evals/run_formula_evals.py), [결과 JSON·이력 CSV](evals/results/) | 케이스별 실제 출력·판정 및 실행 이력 |
| **LLMOps·보안** | [실제 trace 32건](logs/trace.jsonl), [개선 증거](docs/reviews/FINAL_LLMOPS_EVIDENCE.md), [위협 목록](docs/ARCHITECTURE.md) | 실패 출처, 3회 기준점, R1~R8, 공격 7건 |
| **사람 승인·시연 증거** | [평가 승인](docs/reviews/EVAL_APPROVAL.md), [웹 검증표](docs/reviews/WEB_E2E_CHECKLIST.md) | 수행 범위 승인 및 미확인 범위 구분 |
| **에이전트 역할·근거** | [AGENTS](AGENTS.md), [문제 정의](docs/PROBLEM.md), [온톨로지](docs/ontology.yaml) | 책임·경계·근거 추적 |

**최종 제품 검증:** [Actions #46351724915](https://github.com/whd8070/AI-Capstone/actions/runs/46351724915), 평가 소스 `03a09744`: 통합 **50/50**, 수식 **24/24**, 골든 **26/26**, 모의 공격 성공 **0/7**, 로그 직렬화·개인정보 보호 회귀 통과. 50건의 동일 평가 세트에서 기준점 48/50(3회 동일) → R6 49/50 → R7 49/50(되돌림) → R8 50/50. 실제 요청 32건으로 실패·재시연 증거를 보존했습니다. [팀원 승인 기록](docs/reviews/EVAL_APPROVAL.md)에는 11/30 수행한 테스트의 승인 및 채택·기각 정리와 남은 미검증 범위가 있습니다.

**측정 범위:** Evals는 **모의 LLM 응답을 통한 결정적 안전성·회귀 검사**입니다. 실제 Claude/Codex 금융 사실 판단의 정확도나 브라우저 E2E 통과를 의미하지 않습니다.

### Windows PowerShell: 자동 평가 직접 실행

저장소 루트에서 기존 웹 가상환경을 사용합니다. LLM 로그인이나 모델 체크포인트 재다운로드는 필요하지 않습니다. 평가에 필요한 패키지가 없다면 먼저 설치합니다.

```powershell
$py = ".\src\diffusion\.venv\Scripts\python.exe"
git rev-parse --short HEAD
git status --short
& $py --version
& $py -m pip install -r evals/requirements-evals.txt
& $py -m pip install numpy pandas
```

골든·변이 테스트와 통합 Evals, 수식 Evals를 실행합니다. 앞 단계가 실패하면 결과를 통과로 기록하지 않습니다.

```powershell
& $py -m pytest -q tests/test_verification_golden.py tests/test_formula_golden.py tests/test_evals_runner_mutation.py
if ($LASTEXITCODE -eq 0) {
    & $py evals/run_evals.py --change "final interview demo" --golden "26/26 passed" --result-dir evals/local_results/demo
}
& $py evals/run_formula_evals.py --results-dir evals/local_results/demo
```

예상 결과: 통합 50/50(정상 8, 경계 10, 실패 17, 금지 8, 공격 7), 수식 24/24, ASR 0/7 및 unknown=0. pytest의 전체 실행 개수는 26개 골든 외의 변이 테스트도 포함합니다. 위 명령은 결과를 Git 제외 경로인 `evals/local_results/demo`에 저장합니다. 공식 제출 경로에 기록할 때만 두 result-dir 옵션을 생략하고, 실제 결과를 확인한 뒤 선별 반영합니다.

```powershell
Import-Csv .\evals\local_results\demo\history.csv | Select-Object -Last 1
Push-Location .\src\diffusion
try {
    .\.venv\Scripts\python.exe -m unittest -v test_kr_trace test_kr_formula test_kr_formula_agent test_kr_product
} finally { Pop-Location }
```

macOS/Linux는 루트에서 활성화된 Python 3.11 환경으로 위와 동일한 pytest 및 두 eval 러너를 실행합니다. 단위 테스트는 `src/diffusion`에서 실행합니다.

[GitHub Actions](https://github.com/whd8070/AI-Capstone/actions)에서도 동일한 자동 평가를 실행합니다. [최종 제출·면담 안내](docs/FINAL_SUBMISSION.md)에 실사용 로그 확인, 공격 시연, 회차별 근거의 조회 방법을 정리했습니다.

### 제품 홈 최소 편입 비중 및 진행 표시

전략 만들기에서 최소 종목 비중(%)을 입력합니다. 0은 기존 방식, 0.5는 최적화 비중 0.5% 미만 제외 후 비례 재분배입니다. 전략 버전별 저장, 백테스트와 포트폴리오 동일 적용. 위험 재최적화는 하지 않으며 결과에서 재분배 전후 위험값을 확인합니다. 포트폴리오/AI 분석 중 실제 경과 시간, 현재 단계 및 완료 단계 수를 표시합니다. 표시된 이전 실측 시간은 보장된 ETA가 아닙니다.

### 전략 보관함 관리와 차트

홈에서 목록의 사용자 전략 버전을 선택해 상단 고정/고정 해제 또는 삭제할 수 있습니다. 고정은 로컬에 저장되며 계산이나 현재 전략 변경을 유발하지 않습니다. 삭제 확인 후 해당 버전만 보관함에서 제거하고 `strategies/deleted/`에 원본을 보존합니다(영구 삭제 아님). 기본 전략은 삭제 불가, 과거 계산 파일은 유지합니다. 현재 전략을 삭제하면 기본 전략으로 전환하고 이전 결과를 현재 결과로 표시하지 않습니다. 수익률·낙폭 그래프는 흰 배경, 고정 축, 진한 텍스트를 사용합니다.

### 자동 리포트 갱신 및 Trace

설정에서 자동 갱신 끄기(기본), PDF만, PDF+AI 구조화 허용 중 선택하고 저장합니다. REPORT를 사용하는 포트폴리오/정식 백테스트 계산 요청이 기본 데이터 범위를 넘을 때만 별도 프로세스를 시작합니다. 원격 시세 다운로드를 해제했거나 빠른 점검이면 생략합니다. 자동 작업은 24시간 1회로 제한하며 실행 중 중복 요청을 막습니다. 로그인 미확인 시 PDF만 수집하고 기존 수치를 유지합니다. 사용자 지정 건수·완료 호출 토큰/비용 중단 기준을 적용하며 하드 비용 캡은 아닙니다. 웹 시작만으로는 작업을 시작하지 않습니다. 실제 진행 중인 작업은 설정 해제 후에도 완료될 수 있습니다. 수동 수집은 설정에서 열 수 있습니다.

계산은 요청 시점의 컨센서스와 리포트 근거를 SHA-256 스냅샷으로 함께 고정합니다. 검증 완료 후에만 새 스냅샷 포인터를 교체합니다. 갱신 실패/부분 수집 시 기존 검증 데이터 유지; 새 데이터로 다시 계산해야 새 결과가 반영됩니다. 과거 계산 결과와 로컬 스냅샷은 보존합니다. 기존 REPORT 유효성·시점 필터를 그대로 적용하며, 데이터 부족 시 사용자 모르게 수식을 대체하지 않습니다.

`logs/trace.jsonl`: `report_auto_settings`(허용·한도), `report_auto_check`(생략/예약 이유, 계산 데이터 버전, check_id/job_id), `report_auto_started`(워커 시작 및 최종 요청 ID), `report_auto_refresh`(연결 상태·실행 모드, 단계, 다운로드/구조화 수, 갱신 전후 버전, 실패 및 이전 버전 보존). `portfolio_generate`와 `backtest`의 `input.report_auto`로 확인 요청을 연결하고 `output.report_snapshot`에서 계산에 사용한 버전을 확인합니다. 워커 로그는 실행 완료 시 기록되며 비정상 프로세스 종료 시 완료 로그가 없을 수 있어 홈에서 이를 구분 표시합니다. 실제 네이버·CLI 자동 갱신은 별도 E2E 검증이 필요합니다.

### 최근 리포트 우선 적용 정책 (latest_5_krx_sessions_v1)

자동/수동 수집은 요청 기준일까지의 최근 5개 KRX 거래일로 범위를 제한합니다(거래소 일정 XKRX, 기존 기본 데이터 종료일 이후만 신규 다운로드). 매수일 계산에서는 실제 시세 패널의 직전 5거래일 첫날부터 의사결정일까지 공개된 유효 목표가를 종목별로 확인합니다. 최신 유효 목표가 날짜에 여러 증권사가 있으면 증권사별 마지막 유효 리포트의 목표가 중앙값을 사용합니다. 해당 기간 자료가 없으면 기존 90일 컨센서스와 중립 결측 처리를 그대로 적용합니다. 매수일 및 미래 리포트는 제외합니다. 5거래일은 날짜 범위이므로 그 사이 비거래일 공개 자료도 포함합니다. 수집은 배경 작업이며 이전 스냅샷으로 먼저 계산합니다. 전체 과거 누락 구간을 자동으로 소급 수집하지 않습니다. 정책 버전별 결과 경로를 분리하며, 기존 백테스트와 새 정책의 수익률은 직접 동일 조건으로 간주하지 않습니다.

Trace `report_auto_refresh.output.collection_window`에 수집 범위, `portfolio_generate.output.report_policy`와 각 comparison의 `report_source`, `report_date`, `report_nids`에 선택 근거를 기록합니다. `backtest.output.report_policy`는 일별 및 전체 종목-일자별 출처 건수를 기록합니다. `report_source`는 `recent_5_sessions`, `legacy_90d`, `neutral_missing` 중 하나입니다. XKRX 일정은 수집 계획에 사용되며 실제 신호의 거래일은 관측 시세로 결정합니다.

기존 설치 환경은 `python -m pip install "exchange-calendars>=4.5,<5"`를 웹 실행 venv에서 한 번 실행해야 합니다.
