# Audit 8 설계 검토·인계 문서 검증

- 수정판 1~7차를 로컬 Git 이력과 대조했다. 2차는 `9554c96`, 3차는 `e02755a`, 6차는 `1f70cdc`다. 7차의 U-05와 G01~G28은 `4411729`부터 반영됐다. [설계 검토 수정 이력](../../../docs/blueprint/proposals/설계검토_결과/README.md#1-수정-이력-ffbcaf6-대비)
- `adb91c7`의 명세 검사 로그는 기계 44/44·존재 72/72였다. `1238295`에서 G12b를 추가한 뒤 보존한 로그는 45/45·72/72다. 현행 검사기 재실행은 47/47·72/72로 통과했다. README §2는 보존 로그의 요약을 인용하고, 07 §4는 README §2를 가리킨다. [보존 로그](../../../docs/blueprint/proposals/설계검토_결과/검증/실행로그_spec_check.txt)
- `7b71cea`의 인계 당시 모의 실행 로그는 필수 시험 ID 33개 중 16개 실행, 17개 미실행을 기록한다. 현행 모의 실행에서는 필수 ID 33개를 모두 실행했다. 누락·목록 밖·중복은 각각 0개이고 검사 695건에 실패가 없었다. 명세 공백 목록에는 G47과 G51~G57이 남아 있다. [인계 README](../../../docs/blueprint/proposals/설계검토_결과/그록봇_인계/README.md) · [모의 실행 보고서](../../daemon/reports/dry_run.log)

이 검증의 범위는 설계 문서 정합성과 T-OP-00 모의 코어다. 제품 완료는 09의 완료 증거와 T-OP-08로 판정한다. [09 제품목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)

## 로컬 실행 결과

문서 변경 전 새 회귀 시험 4개가 각각 회차 표기, 명세 검사 집계, 인계 단계의 현재 시험 범위, 인계 당시의 부분 실행 표기를 검출했다. 변경 뒤 기존 시험과 함께 통과했다. [회귀 시험](../../tests/test_spec_docs_daemon_status.py)

| 명령 | 결과 |
|---|---|
| `python3 -m unittest tools.tests.test_spec_docs_daemon_status tools.tests.test_daemon_required_test_coverage -v` | 16개 통과 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 검사 47/47, 존재 검사 72/72 통과 |
| `python3 -I tools/daemon/dry_run.py --rules docs/blueprint/proposals/설계검토_결과/daemon_rules.json --tasks tools/daemon/mock_tasks.json --scenario all --require-all --quiet` | 검사 695건, 실패 0건. 필수 시험 ID 33/33 |
| `python3 -m unittest discover -s tools/tests -v` | 1,845개 통과. 로컬 원본 보관 자료를 사용하는 5개와 구형 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 566개 통과, 픽스처 재생성 시험 1개 무시. 내부 생성기 Python 시험은 Dart·TypeScript 도구가 필요한 2개 건너뜀 |
| 규칙 순서·시나리오 API·온톨로지 실행기 독립 Cargo 시험 | 각각 2개, 4개, 4개 통과 |
| 온톨로지 검증기, 제품 목적 추적, 결정 상태, 등록부, 어휘, 검증 자료 검사와 자체 시험 | 모두 통과 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 40개 통과, ShellCheck 미설치로 1개 건너뜀 |

Compose 통합 스모크 실행에는 Docker와 ShellCheck가 필요하다. 이번 로컬 실행은 위 정적 시험까지 수행했다.
