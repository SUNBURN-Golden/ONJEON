# Audit 9 불변식의 과제·시험·증거 연결

이 기록은 [Audit 9 지적](../../../docs/blueprint/audits/2026-12-08_plan_invariants_unowned.md)의 다섯 항목(I6·I10·I15·I16·온톨로지 I1~I7 충돌)과 불변식 대응표 누락을 어떻게 닫았는지 재현 가능한 명령과 관측 결과로 남긴다. 로컬 정적 검사·회귀 시험 증거이며 제품 완료, 실제 서비스 릴리스, T-OP-08 감리 통과 증거가 아니다.

## 변경

| 지적 | 대응 |
| --- | --- |
| I6 필수 시험 ID 없음 | T-AP-02 `evidence-chain-contract`, T-MB-02 `screen-evidence-chain`을 `required_test_ids`·`tests`·`done_criteria`에 등록하고 [불변식 대응표](../../../docs/blueprint/INVARIANT_TESTS.md) I6 행에 연결했다. P14의 완료 증거도 두 시험을 요구한다 |
| I10 강제 과제 없음 | T-CT-06이 `no-paid-ranking-inputs`(`check_leak.py`와 변이 자체 시험)를 소유한다. `infra/ci/deps.json`에 `수수료`와 비교·필요성 경로 glob을 추가했고, T-AP-07·T-AP-09가 실제 비교·판단 경로의 입력 독립성 시험을 소유한다 |
| I15 공개 웹 하위 경로만 린트 | `tools/ci/check_release_copy.py`가 `apps/web`·`apps/mobile`·`services/api/src`·`services/scenario-api/src`의 소스·표시 자원을 훑는다. T-CT-06은 `release-copy-phrase-lint`, T-OP-07은 실제 렌더링·배포 문구 `released-surfaces-no-review-claims`를 소유한다 |
| I16 롤백 스크립트를 만들 과제 없음 | T-OP-05의 `allowed_paths`·`produces`·`conflict_paths`에 `tools/drills/rollback.sh`를 등록하고 드릴을 추가했다. `rollback-manifest-swap`은 실제 후보 서비스 경로 증거를, 드릴은 합성 회귀를 맡는다 |
| 온톨로지 I1~I7이 BLUEPRINT ID와 충돌 | 설계 검증 스크립트(`ontology_check.py`)의 자체 시험 이름과 `결과.txt`·설계안을 `ONTO-I1`~`ONTO-I7`로 바꿨다. 정식 크레이트 `packages/ontology`의 골든 시험은 크레이트 지역 라벨 `I1`~`I7`을 그대로 쓰므로, 과제 명세·설계 문서에서 크레이트 시험을 인용할 때는 `packages/ontology` 경로와 시험 ID를 함께 적어 BLUEPRINT §8의 I1~I18과 구분한다. BLUEPRINT의 I1·I6·I7 참조는 그대로 둔다 |
| 불변식→시험 추적 없음 | [INVARIANT_TESTS.md](../../../docs/blueprint/INVARIANT_TESTS.md)에 I1~I18 행을 두고, T-OP-08의 `invariant-tests-all-verified`가 `tools/release_readiness/check.py`로 행·소유 과제·`required_test_ids`·`tests`·과제 상태·성공 실행 로그를 대조한다 |

## 재현 명령과 관측 결과 (2026-12-08)

```sh
python3 -I tools/ci/check_leak.py
python3 -I tools/ci/check_leak.py --selftest
python3 -I tools/ci/check_release_copy.py
python3 -I tools/ci/check_release_copy.py --selftest
bash tools/drills/rollback.sh
python3 -I -m unittest discover -s tools/ci/tests -v
python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v
python3 -I -m unittest discover -s tools/tests -p test_invariant_id_namespaces.py -v
python3 -m unittest discover -s tools/tests -v
python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
python3 -I tools/ci/check_bootstrap.py --strict-paths
python3 -I tools/release_readiness/check.py --json
python3 -I docs/blueprint/proposals/온톨로지/검증/ontology_check.py "$PWD/target/ontology-runner/debug/ontology-case-runner"
```

| 명령 | 관측 결과 |
| --- | --- |
| `check_leak.py` | 누출 패턴 0건, 종료 코드 0. 자체 시험은 위반 32건·정상 6건을 각각 의도한 규칙으로 판정 |
| `check_release_copy.py` | 출시 문구 위반 0건, 종료 코드 0. 자체 시험은 위반 6건·정상 2건 |
| `rollback.sh` | 합성 릴리스 두 개로 원자 포인터 교체, 변조 3종 거부, 열린 이전 포인터 유지, 사용 제한 보존을 확인하고 `fixture_only`를 출력 |
| `tools/ci/tests` | 28개 통과(Audit 9 과제 경로·그래프 회귀 4개와 `check_build_evidence.py` 자체 시험 포함; `check_release_copy.py` 소비 과제가 T-CT-06을 선행으로 둔다) |
| `test_release_readiness.py` | 55개 통과(불변식 표 누락·중복·미등록 시험·다른 과제 로그·미병합 과제 변이 포함) |
| `test_invariant_id_namespaces.py` | 5개 통과(설계 검증 `결과.txt`의 `ONTO-I1`~`ONTO-I7`, 크레이트 골든 `reference_results.txt`·`releases.rs`의 지역 라벨 I1~I7, T-KN-01 명세·`01_코드설계` 행이 크레이트 시험을 ONTO 이름으로 부르지 않음) |
| `tools/tests` | 1,937개 통과, 6개 건너뜀 |
| `tools/daemon/runner_verify/tests` | 103개 통과 |
| `spec_check.py` | 기계 47/47 · 존재 72/72 통과 |
| `check_bootstrap.py --strict-paths` | G1·G2·G31 위반 0건, 사용할 수 없는 시험 경로 0건. 서킷 브레이커·롤백 드릴의 쓰기 권한과 API 계약 실행기 공급 과제가 등록되어 경고 없이 통과(종료 코드 0) |
| `release_readiness/check.py` | P행 open=20·closed=0·excluded=0, 기능 open=64·closed=0·excluded=0, 불변식 open=18·closed=0·excluded=0, 종료 코드 1(미완료) |
| `ontology_check.py` | 질문 11/11 · 제약 자체 시험 15/15 · 릴리스·문서 모델 시험 25/25 · 금액 표시·비교 10/10, 전체 통과. `git diff`로 `결과.txt`와 출력이 일치 |

## 수정 라운드 3

- 지적: 새 문서가 `packages/ontology` 크레이트 시험이 `ONTO-I1`~`ONTO-I4`를 쓴다고 적어, 크레이트의 실제 라벨(`I1`~`I7`)과 모순됐다.
- 조치: [INVARIANT_TESTS.md](../../../docs/blueprint/INVARIANT_TESTS.md)에 두 이름 공간을 명시하고, `01_코드설계.md`·`03_작업명세.md`·`tasks.json`의 T-KN-01 항목을 크레이트 지역 라벨·시험 ID로 고쳤다. `인계_설계책임/README.md`는 설계 검증 스크립트를 인용하므로 `ONTO-I1`~`ONTO-I7`로 맞췄다.
- 시험: `test_invariant_id_namespaces.py`가 설계 검증 `결과.txt`, 크레이트 골든 `reference_results.txt`·`releases.rs`, T-KN-01 명세의 이름 공간을 검사한다.
- 추가: T-WB-01·T-MB-03이 `tools/ci/check_release_copy.py`를 소비하면서 T-CT-06을 선행으로 두지 않던 그래프 누락을 고치고, `test_ci_checkers.py`에 회귀 시험을 추가했다.

## 수정 라운드 4 (main 병합)

- 지적: `origin/main`(`audit9-plan-no-build-evidence`, PR #803)과 병합하면서 `03_작업명세.md`·`tasks.json`·`tools/ci/tests/test_ci_checkers.py`가 충돌했다. main은 T-WB-01의 `npx next build`·`npm test -- coverage`, T-MB-03의 `flutter build apk --debug`, T-OP-07의 리허설 환경·배포 해시, 그리고 `check_build_evidence.py`를 추가했다. 이 브랜치는 불변식 대응표, `check_release_copy.py`, 롤백 드릴 소유, `released-surfaces-no-review-claims`·`plan-diff-displays-losses`·`private-data-does-not-leak`·`rollback-manifest-swap`·`invariant-tests-all-verified`를 추가했다.
- 조치: 두 의도를 모두 보존하도록 병합했다. T-WB-01·T-MB-03은 실제 빌드 수락 시험과 릴리스 문구 린트·T-CT-06 선행을 함께 가지며, T-OP-07은 실제 리허설 환경·산출물 해시와 `released-surfaces-no-review-claims`를 함께 가진다. `test_ci_checkers.py`의 자체 시험·CLI 루프는 `check_release_copy`와 `check_build_evidence`를 모두 실행한다. 기계 검사·제품 목적·결정 색인·bootstrap 정적 검사는 병합 뒤 다시 통과했다.
- 시험: `tools/ci/tests` 28개, `tools/tests` 1,937개(6개 건너뜀), `spec_check.py` 기계 47/47·존재 72/72, `check_build_evidence.py`·`check_release_copy.py`·`check_bootstrap.py --strict-paths` 각 종료 코드 0.

## 수정 라운드 5 (main #805 병합)

- 지적: `origin/main`(`audit9-plan-history-and-denominator-gaps`, PR #805)과 병합하면서 `docs/BLUEPRINT.md`·`03_작업명세.md`·`tasks.json`·`tools/ci/tests/test_ci_checkers.py`가 충돌했다. main은 `T-DT-07`(서로 다른 두 경로의 조사 에이전트·대조 에이전트), 판매 중지·과거 판본·개정 이력 열거(`history-editions-enumerated`), 독립 경로 분모 근거(`coverage-denominator-basis-independent`), 일일 확인 달성률(`daily-check-achievement-rate`), `check_history_denominator.py`를 추가했다.
- 조치: 두 의도를 모두 보존했다. `I15`·`I16`의 부분 구현 상태는 이 브랜치의 문구 린트·롤백 드릴 증거를, `I17`은 main의 두 경로 조사·독립 분모 계획을 함께 적었다. `T-AP-04`는 `coverage-status-counts-acquired-only`·`coverage-copy-requires-denominator`·`coverage-denominator-basis-independent` 세 시험을 모두 필수로 두고, I17 대응표 행도 두 I17 시험을 함께 연결한다. `T-DT-07` 상세 행과 `check_history_denominator.py` CI 단계를 유지했고, `test_ci_checkers.py`의 자체 시험·CLI 루프는 `check_release_copy`·`check_build_evidence`·`check_history_denominator`를 모두 실행한다.
- 시험: `tools/ci/tests` 29개 통과. `tools/tests` 1,953개 통과(6개 건너뜀). `check_release_copy.py`·`check_history_denominator.py`·`check_product_purpose.py`·`check_leak.py`·`check_build_evidence.py`·`check_bootstrap.py --strict-paths`·`rollback.sh`는 각각 종료 코드 0, `spec_check.py`는 기계 47/47·존재 72/72 통과. `release_readiness/check.py`는 P행 open=20, 기능 open=64, 불변식 open=18, 종료 코드 1(미완료)로 I17의 두 시험을 모두 미등록 증거로 지목한다.

## 한계

- 이 증거는 합성 픽스처·정적 검사·로컬 회귀 결과다. 실제 공시·실제 서비스 릴리스·후보 서비스 롤백 실행은 T-OP-05·T-OP-07·T-OP-08과 09의 완료 증거에서 별도로 판정한다.
- 불변식 대응표의 행과 시험 이름은 기계적으로 대조되지만, 각 시험이 불변식을 실제로 검증하는지는 T-OP-08의 감리 대상이다.
- 온톨로지 이름 공간은 둘이다. 설계 검증 스크립트(`ontology_check.py`)와 `결과.txt`는 `ONTO-I1`~`ONTO-I7`을 쓴다. 정식 크레이트 `packages/ontology`와 그 골든(`tests/releases.rs`, `tests/golden/reference_results.txt`)은 크레이트 지역 라벨 `I1`~`I7`을 유지하며, 이 과제의 allowed_paths 밖이라 바꾸지 않았다. 문서에서는 크레이트 시험을 `packages/ontology` 경로·시험 ID로 한정해 BLUEPRINT §8의 I1~I18과 구분하고, `test_invariant_id_namespaces.py`가 이 구분을 검사한다.
- `release_readiness/check.py`는 완료 증거 등록부가 비어 있어 의도적으로 종료 코드 1을 반환한다. 이는 실패가 아니라 제품 완료 전 상태다.
