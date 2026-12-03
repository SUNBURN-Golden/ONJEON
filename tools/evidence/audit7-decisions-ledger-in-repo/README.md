# Audit 7 저장소 결정 원장 검증

검증일 2026-12-03 · 노드 `audit7-decisions-ledger-in-repo`

저장소 인덱스에서 DEC 원문 22개에 연결되는 결정·추적 항목 24개와 `tasks.json`의 과제·단계·결정 배정 31건을 대조했다. 기존 소유자 선택 C의 등록 범위는 소비자 앱 원문 이미지·발췌 표시를 위한 T-AP-02·T-OP-07의 `release`다. §6과 03의 적용표는 두 과제에 ‘결정 등록’을 표시한다. T-OP-07의 D-03 착수와 D-17·D-18 출시에는 각 결정의 조건이 적용된다. O16의 공개 저장소 발췌 추가·재배포 조건도 해당 원문을 따른다. [결정 원문](../../../docs/decisions/DEC-D-12.md), [저장소 인덱스](../../../docs/decisions/index.json), [작업 묶음 §6](../../../docs/blueprint/proposals/설계검토_결과/README.md#6-결정-게이트-적용과-등록-범위).

## 회귀 검증

| 검증 | 결과 |
| --- | --- |
| CI와 같은 `python3 -I tools/decision_status.py` | 작업 트리에서 통과 |
| 인덱스 삭제, D-09 병합 등록 위조, README §6의 D-12 등록 표기 삭제 | 검사가 실패하고 입력을 보존. `--write`로 생성한 결과가 원래 파일과 바이트 단위로 일치 |
| T-AP-02의 D-12를 `release`에서 `start`로 이동 | 검사와 재생성 모두 실패. 기존 DEC 등록 범위와 일치하지 않는 과제를 진단 |
| 이미 등록된 D-12를 새 과제에 배정하거나 추적 항목 O16을 게이트로 배정 | 적용 범위 변경을 검출. 재생성 뒤 새 과제와 O16은 등록 대기 |
| 알 수 없는 결정 ID, 잘못된 단계·중복 키, 미승인 상태의 등록 | 검사에서 거부 |

변조는 임시 픽스처에서 수행했다. [회귀 시험](../../tests/test_decision_status.py), [CI](../../../.github/workflows/ci.yml).

작업 트리와 기준판을 대조해 과제 67개의 게이트와 수락 기준, 09의 20개 행의 완료 증거·추적 열이 일치함을 확인했다. 과제의 설명 필드 두 곳에 D-12 결정 등록을 반영했다.

## 로컬 시험

| 명령 | 결과 |
| --- | --- |
| 결정·작업 게이트·제품 목적표·워크플로 집중 Python 시험 | 89개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,908개 실행, 1,902개 통과, 기존 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 21개 통과 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 40개 통과, ShellCheck 미설치로 1개 건너뜀 |
| `cargo test --all --locked --offline` | 568개 통과, 기존 무시 1개 |
| 별도 Rust 시험 `order-tests`, `scenario-api`, 온톨로지 실행기 | 각각 2개, 4개, 4개 통과 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 통과 |
| `spec_check.py`, `ontology_check.py`, 제품 목적 대응표·BLUEPRINT 상태와 수치·워크플로·검증 세트·기관 원장 검사 | 통과. 설계 묶음 기계 검사 47/47, 존재 검사 72/72 |
| 데몬 모의 실행 `--scenario all --require-all` | 검사 695개 통과, 필수 시험 ID 33/33 실행 |

전체 Python 시험은 기본 임시 디렉터리에서 실행했다. 보관 공시 표본이 필요한 5개와 이전 botocore에만 적용되는 1개가 건너뛰었다. Docker 통합 smoke와 원격 CI 결과는 이 실행 범위 밖이다.

로컬 결과는 저장소 결정 등록과 작업 계약의 정합성을 입증한다. 앱 플래그 적용과 소비자 기능의 완료 판정은 [09 P14의 증거 기준](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)을 따른다.
