# 공유 계약 검증 증거 · Audit 8

노드 `audit8-evidence-honesty`. T-CT-01·T-CT-02에서 시작한 공유 계약 검증을 현재 트리에서 다시 실행했다. 이전 `generic_checks.log`는 일부 출력만 발췌했고, 이전 `check_compat.log`에는 설명을 직접 덧붙였다. 이 기록에서는 여섯 로그 모두 명령의 표준 출력과 표준 오류를 합쳐 전체를 저장했다. `capture_evidence.sh`가 첫 줄에 실행 명령, 마지막 줄에 실제 종료 코드를 쓴다. 명령 출력에는 치환이나 필터를 적용하지 않았다.

과거 T-CT-01·T-CT-02 기록은 커밋 `e51d82a32e34c96547ba68de3e8a08672c1a909a`의 같은 경로에서 볼 수 있다. [T-CT-03](ct03/EVIDENCE.md)·[T-CT-04](ct04/EVIDENCE.md)의 별도 색인은 해당 과제 실행 시점의 증거다.

## 실행 트리와 도구

| 항목 | 값 |
|---|---|
| 수집 시작 시 HEAD | `d4adbe90ce41d84ca55ba846380cf665e3ac6014` |
| 작업 트리 | 위 커밋과 이 노드의 변경 |
| `packages/schemas` 트리 sha256 (`codegen/evidence/` 제외) | `edb63cdf38d48d95aa04019a64e6ea6528c1991f03a3d84043667936bb2fe381` |
| 로그 묶음 sha256 | `8b00148500e63f9ab97332866333579d650079caf058e258681eefffeb6b2c4a` |
| 해시 계산 | `bash packages/schemas/codegen/tree_hash.sh`. 증거 디렉터리와 Python 캐시를 제외한 파일 경로·내용을 해시한다 |
| 실행 환경 | 2026-11-30 KST, Linux x86_64 |
| Rust | cargo·rustc 1.98.1, Clippy 0.1.98, rustfmt 1.9.0 |
| Python | 3.13.5, boto3 1.43.100 |
| 클라이언트 | Node 24.22.1, TypeScript 5.9.3, Dart 3.13.5 |
| 명령 도구 | Bash 5.2.37, Git 2.47.3 |

## 로그와 결과

| 로그 | 명령과 관측 결과 |
|---|---|
| [build_check.log](build_check.log) | `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh`는 생성물 31개와 Rust·TypeScript·Dart 계약 및 API 빌드를 검사했다. TypeScript 런타임 시험과 Dart 픽스처 왕복을 실행했다. 종료 0 |
| [vocab_check.log](vocab_check.log) | `python3 tools/vocab_check.py`로 정본과 생성 문서를 대조했다. 종료 0 |
| [check_compat.log](check_compat.log) | 태그 목록, 필드 삭제 자체 시험, CI와 같은 `ONJ_COMPAT_ALL_CLIENTS=1`의 `--latest` 호출, 이전 릴리스를 요구하는 호출 순이다. 이전 릴리스가 없을 때 마지막 호출은 종료 코드 2를 반환한다 |
| 이전 계약 릴리스 호환 검사 | HEAD 이력에 이전 `contracts-*` 태그가 없어 필드 삭제 자체 시험을 실행했다. 이전 릴리스를 요구한 호출은 종료 코드 2를 반환했다. 이전 릴리스와의 호환성은 미검증이다. |
| [cargo_test.log](cargo_test.log) | `ONJ_REQUIRE_RULE_02=1` 계약 시험. 로그를 읽는 Python 시험의 Cargo 호출은 수집 중 제외하고, 완성된 임시 증거로 Python 모음 전체를 실행한다. 종료 0 |
| [rule02.log](rule02.log) | 위 계약 시험 출력에 `ONJ_REQUIRE_RULE_02=1`과 `--nocapture`를 사용한 `rule_02` 집중 시험 출력을 이어 붙였다. 시험 두 호출 모두 종료 0 |
| [generic_checks.log](generic_checks.log) | Rust 형식·Clippy·작업 공간 시험, 가상 환경의 도구 Python 시험, 어휘·검증 자료·설계 묶음·생성물 검사. 아홉 명령 모두 종료 0. 도구 시험의 상세 출력에 boto3를 사용하는 시험의 통과 여부와 각 건너뜀 사유가 남는다 |

계약 시험에 포함된 합성 태그는 세 언어의 태그 비교 경로를 시험한다.

<a id="refresh"></a>

## 재생성

저장소 루트에서 실행한다. [로컬 시험 안내](../../../../README.md#로컬-시험)에 따라 Cargo 의존성을 준비하고 `target/test-venv`에 boto3를 설치한다. 계약 빌드는 [Audit 8 CI 도구 버전](../../../../docs/blueprint/audits/2026-11-30_ci_missing_jobs.md)의 TypeScript와 Dart 준비를 따른다. 재생성 스크립트는 가상 환경의 boto3와 조건부 S3 요청 지원을 먼저 확인한 뒤 같은 가상 환경으로 도구 시험을 실행한다.

```bash
bash packages/schemas/codegen/refresh_evidence.sh
```

스크립트는 `target/` 아래 고유한 임시 디렉터리에 로그와 색인을 준비한다. 두 `--latest` 호출의 결과를 대조해 이전 계약 릴리스 호환 검사 행을 생성한다. 수집한 로그를 Cargo 시험이 다시 읽는 일을 피하기 위해 수집 중에는 `python_codegen_suite_passes`만 제외한다. 모든 로그를 모은 뒤 임시 증거에 대해 합성 태그 비교와 증거 자체 검사를 포함한 Python 코드 생성 모음 전체를 실행한다. 수집이나 검사에 실패하면 공개된 색인과 로그는 그대로 유지되고 수집 출력은 임시 디렉터리에 남는다. 모두 통과하고 수집 전후의 HEAD와 스키마 트리 해시가 일치하면 로그를 옮긴 뒤 색인을 마지막으로 교체한다. 실행 환경이 달라지면 성공 후 위 도구 기록을 실제 값에 맞춰 갱신한다.

`test_evidence.py`는 현재 스키마 트리와 로그 묶음의 SHA-256을 각각 색인과 대조한다. 로그 묶음은 이름순으로 정렬한 여섯 로그의 `sha256sum` 출력에 SHA-256을 적용한다. 로그 하나만 교체된 상태도 검사에 실패한다. 명령, 종료 코드, 호환 검사 요약, boto3 시험 실행, 경로·비밀값 누출도 검사한다. 재생성 회귀 시험은 태그 비교 결과에 따른 요약 갱신, 수집 실패, 가상 환경의 의존성 누락, 임시 증거 검사 실패 및 정상 게시를 재현한다. 첫 출시 완료는 [09 제품목적 대응표](../../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 실제 완료 증거를 따른다.

## 재검토 1차 검증

- 도구 시험이 시작된 뒤 실제 수집을 중단했다. 기존 색인과 여섯 로그의 SHA-256이 중단 전과 모두 같았다.
- 재실행은 임시 증거를 대상으로 코드 생성 시험 154개를 통과한 뒤 색인과 로그를 게시했다. 게시 후 일반 작업 공간 Rust 시험은 566개 통과 및 기존 픽스처 재생성 시험 1개 무시로 끝났다.
- 가상 환경의 도구 시험은 1,834개 중 1,828개를 통과했다. 건너뜀 6개는 원본 보관 자료가 필요한 시험 5개와 구형 botocore 전용 시험 1개다. boto3를 사용하는 R2 예산·저장소 회귀의 `ok` 결과는 [공통 검사 로그](generic_checks.log)에 있다.
- 같은 스키마와 증거의 임시 복사본으로 검사한 뒤, 스키마 입력 변경·로그 바이트 변경·boto3 시험 건너뜀을 각각 적용했다. 각 검사는 해당 변경을 감지해 실패했다.
