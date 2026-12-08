# Audit 9 설계 검사 사각지대 — G12·G17·G20과 문서 수치

노드 `audit9-spec-check-blind-spots` · 2026-12-08 · 정적 검사기·문서 정합성 기록

이 기록은 **명세 검사기와 문서 수치**를 검증한다. 09 §6 시험의 실제 실행, 실제 공시·화면·릴리스 완료 증거, 온톨로지 실행기 재실행을 대신하지 않는다. P01~P20 행과 T-OP-08 완료 판정은 계속 09의 실제 완료 증거를 따른다.

## 1. 지적과 수정

| 지적 | 수정 |
|---|---|
| `spec_check.py` G12가 09 §6 제품 목적 시험 ID(원래 아홉, 현재 열아홉)를 보지 않음 | G12가 09 §6 ID 열아홉 개를 과제 `required_test_ids` 등록 검사에 포함. G12c가 §6 원문 ID 집합·정적 목록·등록을 대조하고 §6을 읽지 못하면 실패 |
| G20이 `evidence`의 truthy 여부만 봄 | 비어 있지 않은 문자열 + 관찰 가능한 산출물·실행 표지 + 픽스처·미확보 사유·TBD 거부, `tasks` 실재성, `acceptance_tests` 문자열 목록, 제외 기능의 승인 근거 확인 |
| G17이 `Cargo.toml`·`Cargo.lock`만 잠금 | Cargo·npm·Flutter·Python·Go manifest·lockfile을 모아 허용 경로가 닿는 파일의 `conflict_paths` 잠금 확인. manifest 0개면 실패 |
| README 수치(기계 39/39·존재 59/59, 온톨로지 24/24)가 로그와 다름 | 보존 로그를 현행 실행(기계 48/48·존재 91/91)으로 다시 쓰고, 온톨로지 인용을 `검증/결과.txt` 25/25에 맞춤 |
| `03_작업명세.md:3` schema 0.2, `tasks.json`은 0.3 | schema 0.3으로 수정 |

계약 정본은 [tasks.json](../../../docs/blueprint/proposals/설계검토_결과/tasks.json), [03_작업명세](../../../docs/blueprint/proposals/설계검토_결과/03_작업명세.md), [README §2](../../../docs/blueprint/proposals/설계검토_결과/README.md#2-검증-실행-기록), [spec_check.py](../../../docs/blueprint/proposals/설계검토_결과/검증/spec_check.py)다.

## 2. 검사기

| 검사 | 확인 |
|---|---|
| G12 | 02 계약 필수 시험 ID와 09 §6 제품 목적 시험 ID 열아홉 개 등록 |
| G12c | 09 §6 원문 ID 집합 = G12 목록, 모든 ID 등록. §6 파싱 실패 시 실패 |
| G12b | T-OP-00 필수 ID와 두 시나리오 소스 등록·함수·모의 목록 대조(기존) |
| G17 | Cargo·npm·Flutter·Python·Go manifest·lockfile 24개를 허용 경로와 대조해 `conflict_paths` 잠금 확인 |
| G20 | `feature_registry`의 과제·증거 내용·수락 시험·제외 근거 확인 |

`tasks.json`에는 G17이 새로 검사한 manifest·lockfile 18개를 해당 과제 `conflict_paths`에 등록했다. 새 수정 권한이나 산출물은 늘리지 않았다.

## 3. 실행 결과

전체 출력은 아래 로그에 있다.

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 종료 0, 기계 48/48·존재 91/91 전체 통과 | [spec-check.log](spec-check.log) |
| `python3 -m unittest tools.tests.test_audit9_spec_check_blind_spots -v` | 23개 통과 | [targeted-tests.log](targeted-tests.log) |
| `python3 -m unittest discover -s tools/tests` | 1,987개 통과, 6개 건너뜀 | [full-tools-tests.log](full-tools-tests.log) |
| `python3 -m unittest discover -s tools/ci/tests` | 26개 통과 | [ci-tests.log](ci-tests.log) |
| `python3 -I tools/ci/check_product_purpose.py` | 종료 0 | [product-purpose.log](product-purpose.log) |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | 종료 0 | [bootstrap.log](bootstrap.log) |
| `git diff --check` | 종료 0(출력 없음) | — |

## 4. 해석 제한

- G12·G12c는 09 §6 시험 ID가 **어떤 과제에든 등록**됐는지만 본다. 09가 지정한 담당 과제별 등록은 `tools/ci/check_product_purpose.py`의 `PURPOSE-OWNER`가 계속 검사한다.
- G20의 "관찰 가능한 산출물·실행"은 문자열 표지 검사다. 증거 파일의 실제 생성·출처·해시는 [출시 준비 판정기](../../release_readiness/README.md#evidence-provenance-records)와 T-OP-08 감리가 확인한다.
- G17은 manifest·lockfile 잠금 선언을 검사한다. 실제 병렬 실행에서 잠금이 동작하는지는 데몬의 경로 권한·`conflict_paths` 처리와 실제 실행기 검증이 확인한다.
- 이 기록은 09 §6 시험·제품 화면·실제 데이터·출시 완료 증거를 실행하거나 만들지 않는다.

[감리 기록](../../../docs/blueprint/audits/2026-12-08_spec_check_blind_spots.md) · [결정](../../../docs/decisions/audit9-spec-check-blind-spots.md) · [회귀 시험](../../tests/test_audit9_spec_check_blind_spots.py)
