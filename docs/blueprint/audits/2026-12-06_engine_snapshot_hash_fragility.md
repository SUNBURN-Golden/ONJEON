# Audit 9 입력 스냅샷 해시 재현성

`audit9-engine-snapshot-hash-fragility`의 기준판은 Audit 2에서 도입한 타입 태그·키 정렬·compact UTF-8 JSON의 SHA-256을 사용한다. Audit 4는 문자열 trace의 이스케이프도 JSON으로 통일했다. `0.2.1+snapshot-json-1`에서 추가한 골든을 병합 결과 `0.2.2+snapshot-json-1`에서도 검증한다. [해시 계약](2026-10-26_engine_snapshot_hash_encoding.md) · [문자열 검증](2026-12-04_engine_input_hash_canonical.md) · [해시 구현](../../../packages/rules-engine/src/eval.rs).

`rule-0.2` 골든은 윤년 날짜 `2028-02-29`, 한글·개행·NUL·따옴표·역슬래시·Unicode를 포함한 문자열, 분류명과 금액 `null`, `0`, `3000000000`을 순서대로 담는 목록을 평가 입력으로 넘긴다. 테스트는 `Rule::evaluate`가 반환한 `input_snapshot_hash`를 독립 계산한 고정값과 비교한다. [골든 픽스처](../../../packages/rules-engine/tests/fixtures/snapshot-json-1.mixed-inputs.golden.json) · [회귀 시험](../../../packages/rules-engine/tests/snapshot_hash.rs).

엔진 디렉터리와 하위 디렉터리의 `cargo`는 `rust-toolchain.toml`의 `1.98.1`을 사용한다. 루트의 작업 공간 명령은 CI의 `RUSTUP_TOOLCHAIN`이나 루트 README의 작업 트리별 재정의로 같은 버전을 선택한다. 격리된 rustup 홈에서 전역 기본값과 환경 변수 없이 엔진 디렉터리의 `cargo --version`이 고정 버전을 선택하는지 확인한다. [엔진 도구 체인](../../../packages/rules-engine/rust-toolchain.toml) · [버전 대조 시험](../../../tools/tests/test_ci_rust_toolchain.py) · [루트 실행 안내](../../../README.md#로컬-시험).

## 독립 계산과 음성 대조

저장소 루트에서 Python 표준 라이브러리로 날짜를 1970-01-01부터 `21243`일로 변환하고, 픽스처의 입력을 타입 태그와 함께 직렬화한다.

```sh
python3 - <<'PY'
from datetime import date
from hashlib import sha256
from pathlib import Path
import json

fixture = json.loads(Path(
    "packages/rules-engine/tests/fixtures/snapshot-json-1.mixed-inputs.golden.json"
).read_bytes())
inputs = fixture["inputs"]
days = (date.fromisoformat(inputs["service_date"]) - date(1970, 1, 1)).days
snapshot = {
    "event_code": {"type": "string", "value": inputs["event_code"]},
    "events": {"type": "class_money_list", "value": inputs["events"]},
    "service_date": {"type": "date", "value": days},
}
encoded = json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
digest = sha256(encoded.encode("utf-8")).hexdigest()
assert digest == fixture["input_snapshot_hash"]
print(digest)
PY
```

독립 계산 결과는 `a86563b9624db5d3cb357caaa6ac29b96b14c04b33f2c4c38c3bdc998ea38c21`이다. 기존 `Value::to_string()`과 `이름=값\n` 연결 방식을 일시 복원하자 `178b0f5b7f5405ddc3d8c83ed155f032c078554d96007f7a5f119ecd68c55aeb`가 나와 새 시험이 실패했다. 대조 후 소스를 바이트 단위로 복원했다. 엔진 도구 체인 파일을 추가하기 전에는 격리된 rustup 홈에서 버전 선택 시험이 기본값 없음 오류로 실패했다.

## 로컬 검증

| 실행 | 결과 |
|---|---|
| 엔진 디렉터리에서 `cargo test --locked --offline --lib --test snapshot_hash --test golden` | 34개 통과 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | Rust 571개 통과, 기존 무시 1개. 내장 Python 39개 통과, 코드 생성 Python 158개 실행 중 2개 건너뜀 |
| 순서 보존 워크스페이스·시나리오 API·온톨로지 실행기의 `cargo test --locked --offline` | 각각 2개·4개·4개 통과. 온톨로지 사례 검증도 통과 |
| `python3 -m unittest discover -s tools/tests -p test_ci_rust_toolchain.py -v` | 5개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,909개 실행, 실패 0개, 기존 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과. 첫 실행의 `/tmp` 공간 부족을 확인하고 작업 트리의 `tools/target/`에 임시 디렉터리를 만들어 `TMPDIR`로 지정해 재실행 |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | 41개 실행, 실패 0개, ShellCheck 시험 1개 건너뜀 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 통과 |
| `blueprint_counts.py`, `check_product_purpose.py`, `spec_check.py` | 통과. 엔진 단위·통합 시험 280개와 doctest 3개 등록, 설계 묶음 기계 검사 47/47·존재 검사 72/72 |

이 기록은 I18의 엔진 회귀 증거다. 실제 릴리스 상품의 경계일 계산(P08)과 소비자 화면 숫자에서 약관 원문까지의 추적(P14)은 각 행의 완료 증거를 따른다. [I18](../../BLUEPRINT.md#8-설계-불변식) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

## 수정 1차 공용 Cargo 캐시 재현

실패 로그의 `onjeon_api_types` 시험 바이너리는 공용 `CARGO_TARGET_DIR`에서 실행됐고, `gen.py`와 OpenAPI 픽스처를 `audit9-engine-fixture-only-not-surfaced` 작업 트리에서 찾았다. 시험은 컴파일 시점의 `CARGO_MANIFEST_DIR`를 기준으로 스키마 경로를 해석한다.

이 작업 트리의 `tools/target/` 아래에 로컬 `HEAD`의 Rust 작업 공간 사본을 만들었다. 사본의 `previous` 디렉터리에서 `cargo test -p onjeon-api-types --lib --locked --offline --no-run`으로 시험을 빌드한 뒤 사본을 `current`로 옮겼다. 같은 target으로 시험을 실행하자 Cargo가 바이너리를 재사용했고, 존재하지 않는 `previous/packages/api-types/../schemas/codegen/`에서 `gen.py`와 `tests/`를 찾다가 7개 통과·10개 실패(종료 101)를 재현했다. `current/target`으로 새로 빌드하자 17개 모두 통과했다.

루트 README의 로컬 시험 명령에 `CARGO_TARGET_DIR="$PWD/target"` 내보내기를 추가하고 엔진 README의 직접 실행에도 작업 트리 전용 target을 지정했다. 수정 1차 검증에서는 저장소 루트에서 `CARGO_TARGET_DIR="$PWD/tools/target/audit9-snapshot-round1/cargo"`로 실행했다. [루트 실행 안내](../../../README.md#로컬-시험) · [엔진 시험 명령](../../../packages/rules-engine/README.md#테스트).

Rust `1.98.1`에서 `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline`을 재실행해 Rust 571개 통과·기존 무시 1개를 확인했다. 그중 API 타입 시험 17개와 입력 스냅샷 시험 9개가 모두 통과했다. 별도 사본에서 기존 `이름=값\n` 해시와 문자열·목록의 Rust Debug 표시를 모두 복원하자 새 골든 시험이 `d508932bd2f661b03c476f015cfc11112d2ca870098fc6bb34f1520c8aff9f35`를 반환해 실패했다. Python 독립 계산은 픽스처의 고정값과 다시 일치했다.

작업 트리 내부의 `TMPDIR`를 지정한 첫 Python 도구 시험에서는 온톨로지 임시 파일이 저장소 바깥에 있는지 확인하는 시험 3개가 실패했다. `TMPDIR`, `TEMP`, `TMP`를 해제해 시스템 임시 디렉터리를 사용하자 해당 모듈의 시험 6개가 모두 통과했다. 같은 환경에서 전체 도구 시험은 1,909개 실행·실패 0개·기존 건너뜀 6개였다. 데몬 실행기 검증은 작업 트리 내부 임시 디렉터리에서 84개 모두 통과했다.

## 수정 2차 병합 검증

`main`의 픽스처 공개 상태 변경과 이 작업의 날짜·문자열·목록 골든 및 Rust 버전 고정을 함께 반영했다. 유일한 충돌은 BLUEPRINT §11의 자동 생성 표였다. 병합된 소스에서 `python3 -I tools/blueprint_counts.py --write`로 `0.2.2+snapshot-json-1`, 엔진 단위·통합 시험 282개, doctest 3개를 기록하고 읽기 전용 검사로 대조했다. [BLUEPRINT §11](../../BLUEPRINT.md#11-현재-위치) · [픽스처 공개 상태 검증](2026-12-06_engine_fixture_publication_state.md).

Rust `1.98.1`과 이 작업 트리 전용 Cargo 산출물 경로로 다시 검증했다. 위 Python 독립 계산은 병합된 골든의 SHA-256과 일치했다. `snapshot_hash`·`loader_rejections`·`loader_tightening` 시험 33개가 통과했다. 순서 보존 시험 2개, 시나리오 API 시험 4개, 온톨로지 실행기 시험 4개와 온톨로지 사례 검증도 통과했다.

| 실행 | 결과 |
|---|---|
| `ONJ_COMPAT_ALL_CLIENTS=1 ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | Rust 574개 통과, 기존 무시 1개. 내장 Python 39개와 코드 생성 Python 158개 모두 통과 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust·TypeScript·Dart 계약 빌드와 픽스처 검증 통과 |
| `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 호환 검사 자체 시험 통과. 로컬에 이전 `contracts-*` 태그가 없어 태그 비교 생략 |
| `cargo fmt --all -- --check`, `cargo clippy --locked --offline --all-targets -- -D warnings` | 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | ShellCheck 포함 정적 시험 41개 통과. Docker Compose 미설치로 실기동 생략 |
| 문서·원장 검사와 데몬 모의 실행 | BLUEPRINT 수치·제품목적 대응·설계 명세·기관 원장·어휘·검증 자료 검사 통과. 자료 변조 40건 검출, 데몬 필수 모의 시험 ID 33개 실행 |
| `python3 -m unittest discover -s tools/tests -v` | 1,909개 실행, 실패 0개, 기존 건너뜀 6개 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |

도구 Python 시험의 첫 실행에서는 `tools/target/` 심볼릭 링크 경로와 해석된 경로를 비교한 크롤러·보관·재현 시험에서 실패 7건이 발생했다. 저장소 밖 임시 파일을 요구하는 온톨로지 시험 3개도 실패했다. 시스템 임시 디렉터리에서 해당 시험을 다시 실행해 모두 통과했다.
