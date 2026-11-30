# 공유 계약 검증 증거 · Audit 8

노드 `audit8-evidence-honesty`. T-CT-01·T-CT-02에서 시작한 공유 계약 검증을 현재 트리에서 다시 실행했다. 이전 `generic_checks.log`는 일부 출력만 발췌했고, 이전 `check_compat.log`에는 설명을 직접 덧붙였다. 이 기록에서는 여섯 로그 모두 명령의 표준 출력과 표준 오류를 합쳐 전체를 저장했다. `capture_evidence.sh`가 첫 줄에 실행 명령, 마지막 줄에 실제 종료 코드를 쓴다. 명령 출력에는 치환이나 필터를 적용하지 않았다.

과거 T-CT-01·T-CT-02 기록은 아래 기준 커밋의 같은 경로에서 볼 수 있다. [T-CT-03](ct03/EVIDENCE.md)·[T-CT-04](ct04/EVIDENCE.md)의 별도 색인은 해당 과제 실행 시점의 증거다.

## 실행 트리와 도구

| 항목 | 값 |
|---|---|
| 작업 시작 시 HEAD | `e51d82a32e34c96547ba68de3e8a08672c1a909a` |
| 작업 트리 | 위 커밋과 이 노드의 변경 |
| `packages/schemas` 트리 sha256 (`codegen/evidence/` 제외) | `200c4ea6c038de037ab193b0df427accd52a19ebf18b80677a281f374a714456` |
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
| [check_compat.log](check_compat.log) | 태그 목록, 필드 삭제 자체 시험, CI와 같은 `ONJ_COMPAT_ALL_CLIENTS=1`의 `--latest` 호출, 이전 릴리스를 요구하는 호출 순이다. 종료 코드는 0, 0, 0, 2 |
| [cargo_test.log](cargo_test.log) | `ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test -p onjeon-contracts --locked --offline`. 합성 태그 비교를 포함한 Python 코드 생성 시험 148개 통과. 종료 0 |
| [rule02.log](rule02.log) | 위 계약 시험 출력에 `ONJ_REQUIRE_RULE_02=1`과 `--nocapture`를 사용한 `rule_02` 집중 시험 출력을 이어 붙였다. 시험 두 호출 모두 종료 0 |
| [generic_checks.log](generic_checks.log) | Rust 형식·Clippy·작업 공간 시험(566개 통과, 1개 무시), 도구 Python 시험(1,834개 실행, 6개 건너뜀), 어휘·검증 자료·설계 묶음·생성물 검사. 아홉 명령 모두 종료 0. 검증 자료 자체 시험이 출력한 줄 끝 공백 3개도 보존했다 |

이 체크아웃에는 앞선 `contracts-*` 태그가 없었다. `--latest`는 필드 삭제 자체 시험을 실행했고 `ONJ_REQUIRE_BASELINE=1`을 준 호출은 종료 코드 2를 반환했다. 실제 이전 릴리스와의 호환성은 미검증이다. 계약 시험에 포함된 합성 태그는 세 언어의 태그 비교 경로를 시험한다.

<a id="refresh"></a>

## 재생성

저장소 루트에서 실행한다. [로컬 시험 안내](../../../../README.md#로컬-시험)와 [Audit 8 CI 도구 버전](../../../../docs/blueprint/audits/2026-11-30_ci_missing_jobs.md)에 따라 의존성과 도구를 준비한다. 작업 트리의 기본 Cargo 대상을 사용하고 증거 수집 전에 컴파일한다. 그러면 Cargo는 시험 바이너리의 상대 경로를 출력한다. 새 로그는 무시 경로인 `target/`에 먼저 받는다. `tree_hash.sh`로 계산한 값을 위 SHA-256 행에 기록하고 실행 환경을 갱신한다. Cargo 시험이 내부에서 증거 시험을 실행하므로 먼저 빌드·어휘·호환 로그를 갱신하고, Cargo와 공통 검사 로그는 새 실행이 끝날 때까지 직전 로그를 둔다. 실행이 실패하면 해당 실패 출력을 확인하고 원인을 해결한 뒤 재실행한다.

```bash
set -e
unset CARGO_TARGET_DIR
export CARGO_NET_OFFLINE=true CARGO_TERM_COLOR=never
export ONJEON_ONTOLOGY_RUNNER="$PWD/target/audit8-ontology/debug/ontology-case-runner"
cargo build --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --target-dir target/audit8-ontology
cargo clippy --locked --all-targets -- -D warnings
cargo test --all --locked --offline --no-run
capture() { bash packages/schemas/codegen/capture_evidence.sh "$@"; }
mkdir -p target/audit8-evidence
capture env ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh >target/audit8-evidence/build_check.log
capture python3 tools/vocab_check.py >target/audit8-evidence/vocab_check.log
{
  capture git tag --list 'contracts-*'
  capture bash packages/schemas/codegen/check_compat.sh --selftest
  capture env ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest
  status=0
  capture env ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest || status=$?
  test "$status" -eq 0 || test "$status" -eq 2
} >target/audit8-evidence/check_compat.log
cp target/audit8-evidence/{build_check,vocab_check,check_compat}.log packages/schemas/codegen/evidence/

capture env ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test -p onjeon-contracts --locked --offline >target/audit8-evidence/cargo_test.log
{
  cat target/audit8-evidence/cargo_test.log
  capture env ONJ_REQUIRE_RULE_02=1 cargo test -p onjeon-contracts --locked --offline rule_02 -- --nocapture
} >target/audit8-evidence/rule02.log
{
  capture cargo fmt --all -- --check
  capture cargo clippy --locked --all-targets -- -D warnings
  capture env ONJ_REQUIRE_RULE_02=1 ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline
  capture python3 -m unittest discover -s tools/tests
  capture python3 tools/vocab_check.py
  capture python3 tools/validation_check.py
  capture python3 tools/validation_check.py --selftest
  capture python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
  capture python3 -I packages/schemas/codegen/gen.py --check
} >target/audit8-evidence/generic_checks.log
cp target/audit8-evidence/{cargo_test,rule02,generic_checks}.log packages/schemas/codegen/evidence/
ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests -v
```

`test_evidence.py`는 색인에 찍힌 SHA-256과 현재 스키마 트리 해시가 다르면 실패한다. 로그의 명령·종료 코드·통과 문구와 경로·비밀값 누출도 검사한다. 해시는 `packages/schemas`의 변경을 검출하는 데 사용한다. 이 모음은 공유 계약의 로컬 개발 검증이다. 첫 출시 완료는 [09 제품목적 대응표](../../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 실제 완료 증거를 따른다.

임시 Git 디렉터리에서 같은 최신성 시험을 실행했다. 기록된 해시와 파일이 일치할 때와 증거 로그만 추가했을 때 통과했다. 스키마 입력 파일을 바꾸자 해시 불일치로 실패했다. 수집기 회귀 시험은 표준 출력과 표준 오류의 순서, 빈 줄, 실패 종료 코드가 보존되는지 확인한다.
