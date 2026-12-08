# Audit 9 불변식의 과제·시험·증거 연결

이 기록은 [Audit 9 지적](../../../docs/blueprint/audits/2026-12-08_plan_invariants_unowned.md)의 다섯 항목(I6·I10·I15·I16·온톨로지 I1~I7 충돌)과 불변식 대응표 누락을 어떻게 닫았는지 재현 가능한 명령과 관측 결과로 남긴다. 로컬 정적 검사·회귀 시험 증거이며 제품 완료, 실제 서비스 릴리스, T-OP-08 감리 통과 증거가 아니다.

## 변경

| 지적 | 대응 |
| --- | --- |
| I6 필수 시험 ID 없음 | T-AP-02 `evidence-chain-contract`, T-MB-02 `screen-evidence-chain`을 `required_test_ids`·`tests`·`done_criteria`에 등록하고 [불변식 대응표](../../../docs/blueprint/INVARIANT_TESTS.md) I6 행에 연결했다. P14의 완료 증거도 두 시험을 요구한다 |
| I10 강제 과제 없음 | T-CT-06이 `no-paid-ranking-inputs`(`check_leak.py`와 변이 자체 시험)를 소유한다. `infra/ci/deps.json`에 `수수료`와 비교·필요성 경로 glob을 추가했고, T-AP-07·T-AP-09가 실제 비교·판단 경로의 입력 독립성 시험을 소유한다 |
| I15 공개 웹 하위 경로만 린트 | `tools/ci/check_release_copy.py`가 `apps/web`·`apps/mobile`·`services/api/src`·`services/scenario-api/src`의 소스·표시 자원을 훑는다. T-CT-06은 `release-copy-phrase-lint`, T-OP-07은 실제 렌더링·배포 문구 `released-surfaces-no-review-claims`를 소유한다 |
| I16 롤백 스크립트를 만들 과제 없음 | T-OP-05의 `allowed_paths`·`produces`·`conflict_paths`에 `tools/drills/rollback.sh`를 등록하고 드릴을 추가했다. `rollback-manifest-swap`은 실제 후보 서비스 경로 증거를, 드릴은 합성 회귀를 맡는다 |
| 온톨로지 I1~I7이 BLUEPRINT ID와 충돌 | 온톨로지 자체 시험 이름을 `ONTO-I1`~`ONTO-I7`로 바꾸고 `ontology_check.py`·`결과.txt`·설계안·과제 명세를 함께 갱신했다. BLUEPRINT의 I1·I6·I7 참조는 그대로 둔다 |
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
| `tools/ci/tests` | 26개 통과(Audit 9 과제 경로 회귀 3개 포함) |
| `test_release_readiness.py` | 55개 통과(불변식 표 누락·중복·미등록 시험·다른 과제 로그·미병합 과제 변이 포함) |
| `tools/tests` | 1,922개 통과, 6개 건너뜀 |
| `tools/daemon/runner_verify/tests` | 103개 통과 |
| `spec_check.py` | 기계 47/47 · 존재 72/72 통과 |
| `check_bootstrap.py --strict-paths` | G1·G2·G31 위반 0건, 사용할 수 없는 시험 경로 0건. 서킷 브레이커·롤백 드릴의 쓰기 권한과 API 계약 실행기 공급 과제가 등록되어 경고 없이 통과(종료 코드 0) |
| `release_readiness/check.py` | P행 open=20·closed=0·excluded=0, 기능 open=64·closed=0·excluded=0, 불변식 open=18·closed=0·excluded=0, 종료 코드 1(미완료) |
| `ontology_check.py` | 질문 11/11 · 제약 자체 시험 15/15 · 릴리스·문서 모델 시험 25/25 · 금액 표시·비교 10/10, 전체 통과. `git diff`로 `결과.txt`와 출력이 일치 |

## 한계

- 이 증거는 합성 픽스처·정적 검사·로컬 회귀 결과다. 실제 공시·실제 서비스 릴리스·후보 서비스 롤백 실행은 T-OP-05·T-OP-07·T-OP-08과 09의 완료 증거에서 별도로 판정한다.
- 불변식 대응표의 행과 시험 이름은 기계적으로 대조되지만, 각 시험이 불변식을 실제로 검증하는지는 T-OP-08의 감리 대상이다.
- `release_readiness/check.py`는 완료 증거 등록부가 비어 있어 의도적으로 종료 코드 1을 반환한다. 이는 실패가 아니라 제품 완료 전 상태다.
