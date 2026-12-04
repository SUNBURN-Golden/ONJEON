# Audit 9 HTML 표본 본문 해시 갱신

2026-12-04, `audit9-html-hash-v1-v2-baseline` 작업 트리. 실행 시점의 본문 해시 규칙은 `html-visible-text-v3`였다. BLUEPRINT §4는 이 버전이 보호된 `DATA_PIPELINE_CONTRACT` §3·§3.1에 우선한다고 명시한다. `tasks.json`의 T-DT-05와 작업 명세에도 v3를 적용했다. 보호 계약의 두 행을 직접 정정하려면 해당 경로의 편집 권한이 필요하다. [본문 해시 코드](../../html_content_hash.py) · [BLUEPRINT §4](../../../docs/BLUEPRINT.md#4-시스템-계층).

## R2 원본 대조

`initial-119.json#verify`로 입장·예약한 뒤 고정 원본 키 3개를 조회했다. 예약 순번은 15, 정산 순번은 16이다. 원장과 원본 요청은 합계 27회였다. 각 객체의 길이와 바이트 SHA-256을 표본 목록 및 고정 원본 목록과 대조했다. 로컬 사본에 `python3 -I tools/rebaseline_html_samples.py --raw-dir <raw>`를 실행했다. [원본 사본 제공 결정](../../../docs/decisions/audit7-pipeline-contract-hash-rule.md).

| 표본 | 바이트 | v3 본문 SHA-256 |
|---|---:|---|
| `klia_pub_cancer_compare` | 389915 | `4901d642ea2caf9a587bb1cbbdaf2ff0432c92d37334a15aded2b5efe2ac733a` |
| `klia_pub_cancer_criteria` | 12375 | `b403228297d794e37ff1e0664b6ec4997897c5f7471e88e5b99ce37765676093` |
| `kb_caregiver_cost_html` | 48559 | `b7f283445efd006f81769d794d5d755b96e106d3a4c89974e379175380c9180b` |

CSV의 14행을 필드별로 대조해 HTML 3행의 `content_sha256`과 `content_hash_rule`만 바뀌었음을 확인했다. 같은 사본에 갱신 도구를 다시 실행했을 때 기준값과 CSV 바이트가 일치했다.

## KB 실응답 대조

동일 URL을 두 번 조회했다. 두 바이트 SHA-256은 각각 `54acae942875ee5d813813e45cea7bd2f2b321b4f198e7b920f29fc7e7c33eb3`, `449239050c1a4720851cda713ff7e2585c932c703a70c26503e3687233de47b8`이었다. 두 v3 본문 해시는 모두 `a3af14f38cd9cf39ca96121b106afb0943a0afdda49668578a1a7fd40ef1b9c5`였다.

- 2026-10-09 고정 표본과 비교한 두 응답은 모두 `changed`였다. 정규화 결과에 링크 경로와 표시 텍스트 차이가 있었다.
- 첫 실응답을 임시 비교 기준으로 두고 둘째 실응답을 `detect`로 재생했다. v3 기준으로 `bytes_changed_content_same`이 나왔다. 임시 기준의 버전 표기만 v1으로 바꾸면 `changed`가 나와 버전 불일치 증상을 재현했다.

## 회귀 시험

`ONJEON_ARCHIVE_RAW=<raw> python3 -m unittest discover -s tools/tests -p test_audit7_pipeline_contract_hash_rule.py -v` 7건 통과. 고정 키·본문 기준값·T-DT-05 문구를 확인했다. R2 사본으로 3건을 다시 계산하고, KB의 동일 바이트, 두 바이트 변형의 동일 본문, 가격 변경을 검증했다. [회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

| 프로젝트 검사 | 결과 |
|---|---|
| Python `tools/tests` 전체 | 1,909건 중 1,901건 통과, 8건 건너뜀. 이 노드의 원본 사본 필요 시험 2건은 위 별도 실행에서 통과했다. |
| Python `tools/daemon/runner_verify/tests` 전체 | 84건 통과 |
| Rust `cargo test --all --locked --offline` | 570건 통과, 1건 무시 |
| Rust 독립 시험 | 엔진 JSON 삽입 순서 2건, 시나리오 API 4건, 온톨로지 실행기 4건 통과 |
| 문서·데이터 정합성 | 설계 명세 검사 119건, 검증 자료 변조 시험 40건, 결정 색인·BLUEPRINT 수치·제품목적 대응·기관 원장 검사 통과 |

## 1차 수정 검증

`verify_sources.py detect`의 일반 CLI 경로에서 HTML 표본 3행을 선택해 두 번 실행했다. 첫 실행에서는 `samples.csv`를 사용했다. 둘째 실행에서는 새 출력 디렉터리에 첫 실행의 해시 DB만 복사했다. 두 표본의 `pub.insure.or.kr` robots 차단을 유지해 두 실행 모두 종료 코드는 1이었다. KB는 실제 응답을 받아 다음과 같이 판정했다.

| 실행 | 기준 | KB 결과 | 응답 바이트 SHA-256 |
|---|---|---|---|
| 1 | `samples.csv`의 10월 스냅샷 | `changed` | `0545199176cab83039241590eabac007dbd36b08b4b274e66b9583513cdd1200` |
| 2 | `last_observation`의 첫 응답 | `bytes_changed_content_same` | `f2d0bf7712376df85a3b69e355296e8d785d4e0c4effd2dab7f50a52d71aa74a` |

두 응답의 v3 본문 SHA-256은 `a3af14f38cd9cf39ca96121b106afb0943a0afdda49668578a1a7fd40ef1b9c5`였다. 둘째 실행의 `baseline_sha256`은 첫 응답의 바이트 해시였다. 로컬 회귀 시험은 수집 실패 뒤의 기준 유지, 동일 바이트 재수집, 가격 변경, 규칙 변경과 URL 변경, 보관 기록과 보고서 쓰기 실패도 검사한다. 워크플로의 캐시 전달과 부분 실패 종료 코드는 로컬에서 검사했다. [감지 회귀 시험](../../tests/test_verify_sources.py) · [워크플로 회귀 시험](../../tests/test_workflow_sources.py).

수정 뒤 Python `tools/tests`는 1,915건 중 1,907건 통과, 8건 건너뜀이고 실행기 검증 시험은 84건 통과했다. Rust 워크스페이스는 570건 통과, 1건 무시였고 독립 시험은 10건 통과했다. 설계 명세, 검증 자료와 변조 시험 40건, 기관 원장, 어휘, 결정 색인과 BLUEPRINT 수치 검사도 통과했다.

이 수정에서는 R2 객체를 다시 조회하지 않았다. 10월 기준 해시는 위 실행에서 검증한 값을 사용했다. 보호된 `docs/data/DATA_PIPELINE_CONTRACT.md` §3·§3.1의 두 문구는 경로 편집 허가가 필요한 항목으로 남아 있다.

## 2차 수정 검증

수동 `sources` 워크플로는 작업 요약과 JSON 보고서 업로드 단계가 모두 성공하면 해시 DB를 저장한다. 부분 수집 실패는 계속 종료 코드 1이다. 캐시 키에 `samples.csv`의 해시를 포함해 갱신된 표본 기준값이 같은 브랜치의 이전 관측에 가려지지 않게 했다.

1차 수정에서 받은 KB 실응답 두 건을 CLI 경로로 다시 실행했다. 공개 워크플로와 같은 모드에서는 두 응답 모두 10월 기준의 `changed` 및 `pending_private_archive`로 기록했다. 첫 실행의 DB를 복원해도 미보관 변경은 기준이 되지 않았다. 로컬 비공개 보관소를 지정한 재생에서는 첫 응답을 `changed`, 두 번째 응답을 `bytes_changed_content_same`으로 기록했고, 두 관측이 가리키는 원본의 바이트를 각각 입력과 대조했다. 두 모드 모두 다른 HTML 출처 두 곳의 robots 제한을 유지해 각 실행은 종료 코드 1이었다.

합성 가격 변경 회귀 시험은 세션 값만 바뀐 관측의 기준 갱신, 가격 차이가 생긴 뒤의 기준 유지, 같은 가격 변경이 이어진 재수집에서의 `changed` 재보고를 확인한다. 워크플로 회귀 시험은 부분 실행의 보고서·캐시 준비 신호와 종료 코드, 게시 단계 순서, 요약·보고서 성공 조건을 확인한다. [감지 회귀 시험](../../tests/test_verify_sources.py) · [워크플로 회귀 시험](../../tests/test_workflow_sources.py).

표본 3건의 v3 해시는 위 R2 대조 값을 그대로 사용했다. 계약 회귀 시험은 §3과 §3.1을 각각 읽어 현행 코드 규칙과 대조한다. 두 절의 v1 표기는 작업 범위에서 보호되며 BLUEPRINT §4의 명시적 우선 규칙이 적용된다. [계약 회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

최종 Python `tools/tests`는 1,917건 중 1,909건 통과, 8건 건너뜀이다. 실행기 검증 시험은 R18의 첫 하트비트 대기 시간 초과 뒤 재실행에서 84건 모두 통과했다. Rust 워크스페이스는 570건 통과, 1건 무시였고 독립 시험은 10건 통과했다. Compose 정책 시험은 40건 통과, 1건 건너뜀이다. 설계 명세, 검증 자료와 변조 시험 40건, 온톨로지, 기관 원장, 어휘, BLUEPRINT 수치 및 워크플로 정적 검사도 통과했다.

## 3차 수정 검증

동일한 `--out`에서 표본의 바이트 해시, 본문 해시, 규칙 중 하나만 갱신해도 세 경우 모두 새 CSV 기준을 택했다. 갱신 뒤 세션 값만 바뀐 응답은 `bytes_changed_content_same`이었다. 일반 `detect`가 가격 변경을 기록한 뒤 보관 대기 모드로 재실행하면 `changed` 및 `pending_private_archive`가 유지됐다. 관측 기록 저장 실패 뒤에도 변경을 계속 보고했고, 원본과 관측을 보관한 뒤에는 세션 값만 달라진 응답을 `bytes_changed_content_same`으로 기록했다. 구형 DB는 표본 CSV부터 다시 시작한다. 이전 코드에서 이 세 시험의 다섯 재현 사례가 실패했고 수정 후 모두 통과했다. [감지 회귀 시험](../../tests/test_verify_sources.py).

1차 수정에서 받은 KB 응답 두 건을 같은 출력 디렉터리에서 다시 재생했다. 일반 감지는 첫 응답을 `changed`로 보고했다. 보관 대기 모드는 두 번째 응답을 CSV 기준과 비교해 `changed` 및 `pending_private_archive`로 보고했다. 첫 응답을 로컬 원본 보관소에 저장한 뒤 두 번째 응답은 `last_observation` 기준의 `bytes_changed_content_same`이었다. 두 KLIA 출처의 robots 제한은 각 실행에서 `fetch_failed`로 집계됐다. R2 표본 세 건의 해시는 위의 원본 대조 결과를 사용했다.

직접 계약 검사는 `docs/data/DATA_PIPELINE_CONTRACT.md` §3·§3.1에 보호된 v1 표기가 남아 건너뛰었다. 두 절을 메모리에서 각각 바꿔 한 절만 현행 규칙이면 실패하고 두 절을 모두 갱신하면 통과함을 확인했다. 직접 정정에는 두 문구에 대한 편집 권한이 필요하다. [계약 회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

프로젝트 재실행에서 Python `tools/tests` 1,912건, 실행기 검증 시험 84건, CI 검사 시험 21건, Compose 정책 시험 40건이 통과했다. `tools/tests`에서 보호 계약 직접 검사 1건과 환경이 필요한 8건을, Compose 정책 시험에서 1건을 건너뛰었다. Rust 워크스페이스 570건과 독립 시험 10건이 통과했고 워크스페이스 시험 1건은 무시됐다. 설계 명세 검사 119건, 검증 자료 변조 시험 40건, 온톨로지·기관 원장·어휘·BLUEPRINT 수치 및 결정 색인 검사도 통과했다.

## 4차 수정 검증

기록한 KB 실응답 두 건을 `detect` CLI로 재생했다. 로컬 스테이징과 비공개 보관소는 다운로드 디렉터리와 DB를 공유했다. 워크플로 모드는 별도 디렉터리에서 실행했고, 이전 워크플로 DB와 비공개 보관 실행의 해시 JSON만 전달했다.

| 실행 | KB 비교 기준 | KB 결과 |
|---|---|---|
| 보관 전 워크플로 모드 | `samples.csv` | `changed`, `pending_private_archive` |
| 스테이징 보관 | `samples.csv` | `changed` |
| 비공개 보관 | `samples.csv` | `changed` |
| 보관 해시를 반영한 워크플로 모드 | `archived_baselines` | `bytes_changed_content_same` |

두 보관소에서 각각의 관측과 보관한 원본을 대조했다. 비공개 보관과 마지막 워크플로 재생의 바이트 SHA-256은 1차 기록 표의 두 값이었으며, 마지막 실행은 비공개 보관의 바이트 SHA-256을 기준으로 사용했다. 두 KLIA 출처의 robots 제한으로 각 실행은 종료 코드 1을 유지했다. 저장소의 보관 기준 JSON은 후속 보관값이 게시되기 전의 빈 상태로 시작한다. 이번 재생은 로컬 보관소에서 실행했으며 R2와 GitHub Actions 실행은 확인 범위에 포함하지 않았다. [보관 기준 전달 절차](../../../docs/blueprint/validation/README.md#html-본문-해시) · [감지 회귀 시험](../../tests/test_verify_sources.py) · [워크플로 회귀 시험](../../tests/test_workflow_sources.py).

직접 계약 검사의 건너뛰기를 제거했다. 현재 보호된 문서에서 §3과 §3.1의 두 검사가 모두 실패한다. 메모리에 읽은 문구를 한 절씩 바꾸면 나머지 한 절의 검사가 실패하고, 두 절을 v3로 바꾸면 모두 통과한다. [계약 회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

Python `tools/tests` 1,927건에서 위 계약 시험의 두 절 단언만 실패했고 8건을 건너뛰었다. 실행기 검증 시험 84건, CI 검사 시험 21건, Compose 정책 시험 40건이 통과했고 Compose의 ShellCheck 시험 1건을 건너뛰었다. Rust 워크스페이스 570건과 독립 시험 10건이 통과했고 워크스페이스 시험 1건은 무시됐다. 검증 자료 변조 시험 40건, 설계 명세 검사 119건, 온톨로지·기관 원장·어휘·BLUEPRINT 수치·결정 색인 및 워크플로 정적 검사도 통과했다.

## 5차 수정 검증

문서 위계에 따라 `DATA_PIPELINE_CONTRACT` §3과 §3.1의 적용 규칙을 [BLUEPRINT §4](../../../docs/BLUEPRINT.md#4-시스템-계층)에 각각 명시했다. 보호 계약 원문에는 v1이 남아 있다. 회귀 시험은 두 절의 원문과 정정표를 대조해 적용 규칙이 코드의 `html-visible-text-v3`인지 확인한다. 각 절의 정정 행을 메모리에서 제거하거나 기존·적용 규칙을 바꾸는 여섯 변형은 모두 해당 절의 단언에서 실패했다. [계약 회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

1차 수정에서 저장한 KB 응답을 `detect` CLI로 다시 재생했다. 첫 응답은 보관 전 `changed` 및 `pending_private_archive`였고, 로컬 보관소에 저장한 원본 바이트와 관측의 해시가 일치했다. 내보낸 보관 기준을 읽은 다음 응답은 `archived_baselines`를 기준으로 `bytes_changed_content_same`이었다. 각 실행에서 KLIA 두 곳은 robots 제한으로 `fetch_failed`였고 종료 코드는 1이었다. 세 표본의 v3 기준값은 기존 R2 대조 증거를 사용했다.

| 프로젝트 검사 | 결과 |
|---|---|
| Python `tools/tests` 전체 | 1,927건 중 1,919건 통과, 8건 건너뜀. 두 계약 절 검사는 모두 통과했다. 건너뛴 시험에는 R2 로컬 사본이 필요한 2건이 포함된다. |
| Python 실행기·CI·Compose 정책 | 각각 84건·21건·40건 통과, Compose의 ShellCheck 시험 1건 건너뜀 |
| Rust 워크스페이스 및 독립 시험 | 워크스페이스 570건 통과, 1건 무시. 독립 시험 10건 통과 |
| 문서·데이터 정합성 | 설계 명세 119건, 검증 자료 변조 시험 40건, 온톨로지·기관 원장·어휘·BLUEPRINT 수치·결정 색인·워크플로 정적 검사 통과 |

P02·P03 완료 판정은 문서 종류별 실제 확보율, R2 관측 목록 대조, 변경 감지부터 영향 재처리까지의 실행 기록과 공개 화면 증거를 요구한다. [09 제품목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).
