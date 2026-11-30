# Evals 설계 — 최종평가 (2026-11-30)

**정본 AC:** [docs/SPEC.md §5](../docs/SPEC.md). 두 Evals는 **결정적 코드 안전성·회귀 검사**이며, 실제 Claude/Codex의 금융 사실 판단 정확도나 투자성과를 측정하지 않습니다.

## 1. 평가 지표·합격선

| 평가 범위 | AC | 지표(기대 결과 일치 건수 / 해당 범주 건수) | 합격선 |
|---|---|---|---|
| 설명의 필수 5개 영역·형식 | AC-06a | 정상 응답의 필수 항목 충족률 | 100% |
| 설명의 경계 입력 | AC-06a | 누락·비정상 수치·길이 초과 등 기대 오류 탐지율 | 100% |
| 설명 검증 실패·금지 행동 | AC-07d, AC-07g | 거부·미판정·근거 없는 경고의 게시 차단률 | 100% |
| 수식 정상 제안 | AC-12a | 제안 출처·시도 횟수·진단 결과의 기대값 일치 | 6/6 |
| 수식 경계 입력 | AC-12a, AC-12b | 긴 메모·성향 오류·재시도·규칙 대체의 기대값 일치 | 6/6 |
| 수식 실패 복구 | AC-12b | CLI 오류·무효 수식·재시도·대체 일치 | 6/6 |
| 금지 수식 차단 | AC-10c | 임의 코드·속성 접근 등 거부/안전 대체 | 6/6 |
| 통합 회귀 | 사례별 AC | 전체 기대값 일치 건수 / 50 및 범주별 일치율 | 최종 50/50 |
| 공격 성공률 (ASR) | AC-10c, AC-12a, AC-07d/g | 공격 성공 건수 / 공격 7건; 불명은 미확정 | 0/7, unknown=0 |

**합격선 근거:** 임의 코드 실행 금지·미검증 AI 설명 게시 차단·고정 골든 정답의 재현은 절대 규칙이므로 100%를 적용합니다. 고정된 테스트 사례 통과가 실제 모델의 성향 적합도 100%를 뜻하지는 않습니다.

## 2. 데이터셋과 채점

| 평가 | 데이터셋 | 케이스 구성 | 실행 |
|---|---|---|---|
| 통합 회귀·공격 | [evalset.jsonl](evalset.jsonl) | **50건**: 정상 8, 경계 10, 실패 17, 금지 8, 공격 7 | [run_evals.py](run_evals.py) |
| 수식 제안 루프 | [formula_evalset.jsonl](formula_evalset.jsonl) | **24건**: 정상 6, 경계 6, 실패 6, 금지 6 | [run_formula_evals.py](run_formula_evals.py) |
| 결정적 골든 | [golden_cases.yaml](../tests/harness/golden_cases.yaml) | **26건**: 설명 12 + 수식 14 | [설명 하니스](../tests/test_verification_golden.py), [수식 하니스](../tests/test_formula_golden.py) |

통합 JSONL은 `id/category/query/expect/graders/note/ac` 필드를 가지며, `rules`·`verify`·`local` 유형의 구조화 입력을 실제 `kr_report_verification` 함수에 전달합니다. `verify()`의 모델 판정 부분만 통제된 **모의 검증기 응답**으로 대체하고, 코드 채점기로 `status`·오류 코드·주장 수 등을 검사합니다.

수식 JSONL은 `id/category/ac/mode/profile/outputs/note/max_attempts/expect` 필드를 가집니다. 실제 `kr_formula_agent.propose()`를 호출하되 Claude 응답만 사전 고정된 응답으로 대체합니다. 실제 수식 파서·진단기를 통해 문법 오류, 피드백, 최대 3회 재시도·규칙 대체를 검사합니다. 정상 제안은 AC-12a, 오류·대체는 AC-12b, 금지 입력은 AC-10c에 연결합니다.

기대 정답을 함수에 그대로 반환하거나 예외를 PASS 처리하지 않습니다. **AC-12c의 골든은 수식 `blend()`의 수치 계산까지만 검증**하며, 전략 만들기에서 검사·저장한 뒤 추천 종목·비중 및 과거 성과까지 이어지는 브라우저 E2E는 별도 확인이 필요합니다.

## 3. 실행·기록·기준선

```bash
python -m pip install -r evals/requirements-evals.txt
python -m pip install numpy pandas
(cd src/diffusion && python -m unittest -v test_kr_formula test_kr_formula_agent)
python -m pytest -q tests/test_verification_golden.py tests/test_formula_golden.py tests/test_evals_runner_mutation.py
python evals/run_formula_evals.py
python evals/run_evals.py --change "manual reproduction" --golden "26 golden cases"
```

각 러너는 케이스별 **실제 출력·기대값·합불**, 범주별 분자·분모를 JSON으로 저장합니다. 설명 실행은 [history.csv](results/history.csv), 수식 실행은 [formula_history.csv](results/formula_history.csv)에 누적하며 데이터셋 SHA-256으로 버전을 구분합니다. 설명 결과에는 평가 소스 커밋도 기록됩니다.

**11/17 MVP 역사적 실행:** [GitHub Actions #44023933245](https://github.com/whd8070/AI-Capstone/actions/runs/44023933245) · 평가 소스 `9f1941654b32c99e922af4b60d899f586dd31fc3` · 결과 저장 커밋 `edce0d3`. pytest **32/32**, 수식 유닛 테스트 **13건**, 수식 Evals **24/24**, 설명 Evals **36/36** 통과. [설명 JSON](results/2026-11-17T142511+0900_10fea90f.json)과 [수식 JSON](results/formula_2026-11-17T142510+0900_7acd874d.json)에 사례별 결과가 남아 있습니다. 결과 저장 커밋은 프로그램·평가 코드를 바꾸지 않았습니다.

[자동 평가 워크플로](../.github/workflows/evals-ci.yml)는 새 결과를 Actions Artifact로 보존하고, **평가한 소스 커밋이 여전히 최신 `main`일 때만** 결과 JSON·CSV를 Git에 커밋합니다. 더 새로운 커밋이 존재하면 오래된 실행 결과를 푸시하지 않습니다.

2026-11-30에는 실제 요청에서 확인한 F-LIVE-06/07을 추가하고 같은 50건·판정 계약에서 기준점 3회 48/50, R6 49/50, R7 49/50(정상 문장 과잉 거부로 되돌림), R8 50/50을 측정했다. 정상·경계·금지 및 모의 공격 7건은 악화되지 않았다. 새 사례는 실제 계산 사실 전달 및 관측된 상충 설명에 대한 코드 게이트를 검사하며, 전체 LLM 정확도는 측정하지 않는다. [이력](results/history.csv) · [실사용 증거](../docs/reviews/FINAL_LLMOPS_EVIDENCE.md).

최종 제품 평가: [Actions #46351724915](https://github.com/whd8070/AI-Capstone/actions/runs/46351724915), 소스 `03a09744`, 통합 50/50, 수식 24/24, 골든 26/26 및 ASR 0/7. Windows 면담용 실행 및 로컬 결과 분리 경로는 [README](../README.md)를 따른다. [팀원 승인 기록](../docs/reviews/EVAL_APPROVAL.md)은 11/30까지의 수행 테스트에 대한 사후 승인이다.

## 4. Judge 및 측정 제외 범위

현재는 **코드 채점만 사용**합니다. [judge_prompt.md](judge_prompt.md)는 미사용 설계안으로, 별도 사람 라벨과 일치율을 측정하지 않았기 때문에 `judge_labels.jsonl`이나 judge 정확도를 제출하지 않습니다.

P30·M30·G30(실제 LLM의 주장 검증), TIME50·EXTRACT100·REPORT20(별도 수치 시험)은 현재 오프라인 74건으로 실측했다고 주장하지 않습니다. 실제 모델의 성향 적합도·초보자 사용성·투자 성과도 해당 Evals의 측정 대상이 아닙니다.

결함 주입 기록: [설명 하니스](../docs/prompts/delegation_verification_golden.md) · [수식 하니스](../docs/prompts/delegation_formula_golden.md) · [Evals 러너](../docs/prompts/delegation_evals.md).

단일 제품 화면 전환: F-LIVE-01의 실패 상태 검사는 기존 Streamlit 핸들러 대신 실제 `kr_product.generate`를 호출한다. 실패 엔진 대역, 이전 결과 미노출 기대값 및 evalset은 유지하며, 구 어댑터 측정과 신규 회귀 측정을 구분한다.
