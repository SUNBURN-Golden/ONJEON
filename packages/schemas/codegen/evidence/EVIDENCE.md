# 공유 계약 검증 증거

Audit 9에서 엔진 결과의 `publication_state`를 공유 계약에 추가했다. 이어 OpenAPI 전용 TypeScript 구조체에 파서를 추가하고 계약 검증을 다시 실행했다. `capture_evidence.sh`는 명령의 표준 출력과 표준 오류 전체를 기록한다. 각 실행의 첫 줄에는 명령, 마지막 줄에는 실제 종료 코드가 있다.

과거 T-CT-01·T-CT-02 기록은 커밋 `a521c445cde4f22c8199f72f8693e5131ef5cac5`의 같은 경로에서 볼 수 있다. 그 기록의 §6.9는 당시 시험의 건너뜀 경로를 설명한다. 현재 rule-0.2 왕복 시험은 항상 규칙을 로드하고 세 가지 결과를 검사한다. T-CT-01·02, [T-CT-03](ct03/EVIDENCE.md), [T-CT-04](ct04/EVIDENCE.md) 기록의 스키마 SHA-256을 각각 해당 커밋에서 다시 계산해 대조했다.

## 실행 트리와 도구

| 항목 | 값 |
|---|---|
| 수집 시작 시 HEAD | `4c81baa4b74298ad86a3e7478cd337edd20233cc` |
| 수집 시작 HEAD의 `packages/schemas` Git 트리 | `141f86c393b4894cc2262311a4da15546bc4a4df` |
| 검사 대상 | 위 HEAD에서 준비한 작업 트리. 커밋 전 편집을 포함하는 실제 검사 대상은 아래 SHA-256으로 확인한다 |
| `packages/schemas` 트리 sha256 (`codegen/evidence/` 제외) | `085eda6a3a9290c881735eb11568cc8a1467cad0f61ad1bd35acbfdda8c9aa44` |
| 수집 출처와 로그 묶음 sha256 | `a0e418189a4961bfa6bc3bff8b17f5cfb89249ec4422108b99b765919fe2dde3` |
| 해시 계산 | `bash packages/schemas/codegen/tree_hash.sh`. 증거 디렉터리와 Python 캐시를 제외한 파일 경로·내용을 해시한다 |
| 실행 환경 | 2026-12-31 KST, Linux x86_64 |
| Rust | cargo·rustc 1.98.1, Clippy 0.1.98, rustfmt 1.9.0 |
| Python | 3.13.5, boto3 1.43.100 |
| 클라이언트 | Node 24.24.0, TypeScript 5.9.3, Dart 3.13.5 |
| 명령 도구 | Bash 5.2.37, Git 2.47.3 |

## 로그와 결과

| 로그 | 명령과 관측 결과 |
|---|---|
| [build_check.log](build_check.log) | `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh`는 생성물 33개와 Rust·TypeScript·Dart 계약 및 API 빌드를 검사했다. TypeScript 공유 계약 26건과 OpenAPI 13건의 런타임 시험, Dart 픽스처 왕복을 실행했다. 종료 0 |
| [vocab_check.log](vocab_check.log) | `python3 tools/vocab_check.py`로 고정 어휘 1.9.0 기준판, 현행 정본, 생성 문서를 대조했다. 종료 0 |
| [check_compat.log](check_compat.log) | 태그 목록, 필드 삭제 자체 시험, CI와 같은 `ONJ_COMPAT_ALL_CLIENTS=1`의 `--latest` 호출, 이전 릴리스를 요구하는 호출 순이다. 이전 릴리스가 없을 때 마지막 호출은 종료 코드 2를 반환한다 |
| 이전 계약 릴리스 호환 검사 | 이전 `contracts-*` 태그와의 구조 비교에서 호환성을 깨는 변경을 확인했다. 계약 버전 증가가 이 변경을 허용해 검사는 종료 코드 0을 반환했고 이전 클라이언트 탐침은 건너뛰었다. |
| [cargo_test.log](cargo_test.log) | 계약 시험. 현행 엔진은 rule-0.1 결과에도 `contract_effect.kind=none`을 반환하며, 효과 필드가 생략된 과거 응답도 공유 계약으로 왕복한다. 로그를 읽는 Python 시험의 Cargo 호출은 수집 중 제외하고, 완성된 임시 증거로 Python 모음 전체를 실행한다. 종료 0 |
| [rule02.log](rule02.log) | 계약 시험 출력과 기본 `rule_02` 집중 시험 출력. rule-0.2 규칙이 자격 참·거짓·모름에서 `applies`·`none`·`undetermined`를 반환하고 각 효과 필드가 계약 타입으로 왕복한다. 두 호출 모두 종료 0 |
| [generic_checks.log](generic_checks.log) | Rust 형식·Clippy·작업 공간 시험, 가상 환경의 도구 Python 시험, 어휘·검증 자료·설계 묶음·생성물 검사. 아홉 명령 모두 종료 0. 도구 시험의 상세 출력에 boto3를 사용하는 시험의 통과 여부와 각 건너뜀 사유가 남는다 |

계약 시험에 포함된 합성 태그는 세 언어의 태그 비교 경로를 시험한다.

<a id="refresh"></a>

## 재생성

저장소 루트에서 실행한다. [로컬 시험 안내](../../../../README.md#로컬-시험)에 따라 Cargo 의존성을 준비하고, CI와 같은 Python 버전과 의존성으로 `target/test-venv`를 만든다. 계약 빌드는 [Audit 8 CI 도구 버전](../../../../docs/blueprint/audits/2026-11-30_ci_missing_jobs.md)의 TypeScript와 Dart 준비를 따른다. 재생성 스크립트는 가상 환경의 Python 버전, boto3와 조건부 S3 요청 지원을 확인한 뒤 그 환경으로 도구 시험을 실행한다.

```bash
bash packages/schemas/codegen/refresh_evidence.sh
```

스크립트는 `target/` 아래 고유한 임시 디렉터리에 로그와 색인을 준비한다. 두 `--latest` 호출의 결과를 대조해 이전 계약 릴리스 호환 검사 행을 생성한다. 수집한 로그를 Cargo 시험이 다시 읽는 일을 피하기 위해 수집 중에는 `python_codegen_suite_passes`만 제외한다. 모든 로그를 모은 뒤 임시 증거에 대해 합성 태그 비교와 증거 자체 검사를 포함한 Python 코드 생성 모음 전체를 실행한다. 수집이나 검사에 실패하면 공개된 색인과 로그는 그대로 유지되고 수집 출력은 임시 디렉터리에 남는다. 모두 통과하고 수집 전후의 HEAD와 스키마 트리 해시가 일치하면 로그를 옮긴 뒤 색인을 마지막으로 교체한다. 실행 환경이 달라지면 성공 후 위 도구 기록을 실제 값에 맞춰 갱신한다.

`test_evidence.py`는 작업 트리의 파일 경로와 바이트에서 스키마 SHA-256을 직접 계산한다. 수집 시작 커밋의 `packages/schemas` 트리를 Git에서 읽어 기록한 트리 ID와 대조한다. HEAD, Git 트리 ID, 작업 트리 SHA-256을 각각 한 줄에 기록하고 이름순 여섯 로그의 `sha256sum` 출력을 붙여 묶음 SHA-256을 다시 계산한다. 명령, 종료 코드, 호환 검사 요약, boto3 시험 실행, 경로·비밀값 누출도 검사한다. 기본 Python 코드 생성 모음은 `capture_generic_checks.sh`로 아홉 명령을 다시 실행하고 `generic_checks.log` 전체를 대조한다. 회귀 시험은 실제 수집 로그에서 Rust 시험 결과 한 줄을 삭제하고 묶음 해시를 다시 계산한 뒤 본문 대조가 실패하는지 확인한다.

같은 도구와 의존성으로 `bash packages/schemas/codegen/refresh_evidence.sh --check`를 실행하면 새로 수집한 여섯 로그 전체를 게시본과 비교하고 색인의 해시를 다시 확인한다. Rust 시험 출력의 순서를 고정하고, 비교에서 Cargo·unittest·Node의 경과 시간만 치환한다. `--check`는 게시된 증거를 교체하지 않는다. 재생성 회귀 시험은 로그 줄 삭제, 태그 비교 결과에 따른 요약 갱신, 수집 실패, 가상 환경의 의존성 누락, 임시 증거 검사 실패 및 정상 게시를 재현한다. 첫 출시 완료는 [09 제품목적 대응표](../../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 실제 완료 증거를 따른다.

## 어휘 회귀 검증

원장 회귀 시험은 정본의 `host_access.reachable.maps_to`가 `unqueried`인지, 모든 호스트 접근 결과에서 `archived`가 배제되는지 확인한다. 호환 검사 회귀 시험은 이전 기준판의 이 매핑만 정정하고, 이후 되돌림과 다른 매핑·정의 변경을 거부하는지 확인한다. [Audit 9 결정](../../../../docs/decisions/audit9-acquisition-status-fetched-not-archived.md) · [공통 검사 로그](generic_checks.log)

도구 시험은 `rule_operator.str`를 삭제하고 버전을 올린 뒤 생성 문서를 맞춰도 일반 검사와 `--write`가 실패하는지 확인한다. 축 삭제, 코드 개명, 정의 변경, 기준판 누락, 버전 상향 없는 추가도 거부한다. 버전을 올린 추가 변경은 통과한다. 고정 기준판 이후에 추가된 값의 삭제는 `--additive-since`로 받은 변경 전 기준판에서 검출한다. [공통 검사 로그](generic_checks.log).
