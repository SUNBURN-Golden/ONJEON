# Audit 9 설계 검사 사각지대 — G12·G17·G20과 문서 수치

노드 `audit9-spec-check-blind-spots` · 2026-12-08 · 단일 기준 `docs/BLUEPRINT.md`

## 1. 지적

Audit 9 finding은 설계 묶음의 자체 검사기와 문서 수치에 다섯 사각지대가 있다고 지적했다.

1. `spec_check.py` G12는 02 계약 쪽 필수 시험 ID만 봤고, 09 §6이 제품 목적 시험으로 지정한 ID(지적 당시 아홉 개, 현재 열아홉 개)는 설계 검사 밖이었다.
2. G20은 `feature_registry`의 `evidence`가 truthy한지만 확인했다. 픽스처 통과, 미확보 사유 기록, 문자열이 아닌 값도 통과할 수 있었다.
3. G17은 `Cargo.toml`·`Cargo.lock`만 공용 manifest·lockfile로 잠갔다. `package.json`·`package-lock.json`·`pubspec.yaml`·`pubspec.lock`은 허용 경로에 있어도 `conflict_paths` 없이 지나갔다.
4. `README.md` §2의 검사 수치가 보존 로그와 어긋난 상태가 있었다(기계 39/39·존재 59/59 대 로그 44/44·72/72). 온톨로지 수치도 `검증/결과.txt`의 25/25와 다른 24/24를 인용했다.
5. `03_작업명세.md:3`은 schema 0.2라고 적었지만 `tasks.json`은 `onjeon-tasks-0.3`이었다.

## 2. 변경

| 위치 | 변경 |
|---|---|
| `검증/spec_check.py` G12·G12c | 09 §6 시험 ID 열아홉 개를 G12 등록 검사에 추가하고, G12c가 09 §6 원문 ID 집합과 정적 목록·과제 등록을 대조한다. §6을 읽지 못하면 실패한다(닫힌 실패). |
| `검증/spec_check.py` G17 | `SHARED_MANIFEST_NAMES`(Cargo·npm·Flutter·Python·Go)와 `shared_manifest_paths()`로 저장소의 manifest·lockfile과 과제가 명시한 미생성 경로를 모아, 허용 경로가 닿는 파일을 `conflict_paths`가 잠그는지 검사한다. manifest를 하나도 못 찾으면 실패한다. |
| `검증/spec_check.py` G20 | `evidence`가 비어 있지 않은 문자열이고 관찰 가능한 산출물·실행(실제·공시·원본·릴리스·화면·캡처·로그·기록·보고·검수·실행·시험·E2E)을 가리키는지, `fixture_only`·`origin=fixture`·합성 픽스처·시험 전용·미확보 사유·TBD/TODO/추후/예정만으로 완료를 주장하지 않는지, `tasks`가 실재 과제 목록이고 `acceptance_tests`가 비어 있지 않은 문자열 목록인지 검사한다. 제외 기능은 승인된 범위 결정 문자열을 요구한다. |
| `tasks.json` | G17이 새로 검사한 manifest·lockfile 18개를 해당 과제의 `conflict_paths`에 추가했다(T-CT-03·T-TW-02·T-TW-04·T-TW-05·T-DT-04·T-DT-05·T-MB-01·T-MB-03·T-WB-01). 새 권한이나 산출물은 늘리지 않았다. |
| `README.md` §2 | 보존 로그를 현행 검사기 실행(기계 48/48·존재 91/91)으로 다시 쓰고, 온톨로지 인용을 `검증/결과.txt`의 25/25에 맞췄다. |
| `03_작업명세.md:3` | schema 0.2 → schema 0.3(`tasks.json`의 `onjeon-tasks-0.3`과 일치). |
| `02_구현계약.md` | 현재 온톨로지 실행 기록 인용을 25/25로 맞췄다. |
| `tools/ci/README.md` | "G12 목록은 바뀌지 않는다"는 낡은 설명을 G12/G12c가 09 §6 ID를 포함한다는 설명으로 고쳤다. |

## 3. 검사

[회귀 시험](../../../tools/tests/test_audit9_spec_check_blind_spots.py)은 다음을 확인한다.

- 09 §6 ID 열아홉 개 각각을 과제 필수 목록에서 빼면 G12가 실패하고 G12c도 실패한다. `tests`·`done_criteria`에만 남겨도 등록으로 세지 않는다.
- 09 §6에 새 ID를 넣거나 기존 ID를 빼거나 §6을 읽지 못하게 하면 G12c가 목록 차이·미등록을 보고 실패한다.
- `package.json`·`package-lock.json`·`pubspec.yaml`·`pubspec.lock`·패키지 `Cargo.toml`을 허용하면서 `conflict_paths`에서 빼면 G17이 실패한다. glob으로 잠그는 정상 변이는 통과하고, manifest를 하나도 못 찾으면 실패한다.
- G20은 빈/비문자열/픽스처 전용/미확보 사유/TBD 증거, 빈 수락 시험, 실재하지 않는 과제 참조, 근거 없는 제외를 실패로 처리한다.
- `03_작업명세`의 schema 표기가 `tasks.json`과 같고, README §2의 spec_check 요약이 보존 로그·현행 검사 수치와 같으며, 온톨로지 인용이 `검증/결과.txt`의 25/25와 같다.

이 검사는 명세·문서의 정합성만 본다. 실제 09 §6 시험의 실행, 제품 완료 증거, 온톨로지 실행기의 재실행을 대신하지 않는다.

[실행 기록](../../../tools/evidence/audit9-spec-check-blind-spots/README.md) · [결정](../../decisions/audit9-spec-check-blind-spots.md)
