# audit10-enum-forward-compat evidence

기록일: 2026-12-09. 노드: `audit10-enum-forward-compat` (fix round 1).

## 감리 지적

`packages/schemas/README.md:45`(감리 지적 당시 48행)는 계약 정책이 새 enum 값을 minor로 본다고 적었지만, 생성된
Rust·Dart·TypeScript 클라이언트는 알 수 없는 enum 값을 거부한다. OpenAPI 요청 헤더에는
클라이언트가 지원하는 계약 범위를 선언하는 헤더가 없고(`X-Onjeon-Release-Id` 응답 헤더만 있다),
호환 검사기의 탐침은 새 값이 아닌 이전·새 어휘의 공통 값만 골라 새 값을 읽는지 시험하지 않았다.
그래서 "새 enum 값은 minor"라는 판정과 실제 클라이언트 동작이 모순됐다.

## 결정

[`docs/decisions/audit10-enum-forward-compat.md`](../../../docs/decisions/audit10-enum-forward-compat.md).

- **구버전 필드가 이미 읽는 축에 새 enum 값을 추가하는 것은 깨지는 변경이다.** 생성 클라이언트가
  그 값을 거부하므로 `packages/schemas`(contracts)의 major 변경이고, `0.x`에서는 minor 상향이
  major 상향을 대신한다. 새 축·새 타입·선택 필드 추가와, 구버전 필드가 읽지 않는 축의 값 추가는
  계속 minor다. 이번 변경은 스키마 모양을 바꾸지 않으므로 contracts 버전은 올리지 않았다.
- **조용한 fallback이나 능력 헤더는 넣지 않았다.** 새 보험 상태를 옛 값으로 대신 보여 주는 것은
  `ONJ-AP-V-001`(알 수 없는 enum은 성공으로 처리하지 않음)과 충돌한다. 설치된 앱의 계약 범위
  관문이 필요하면 02 §5의 앱 선언 행을 서버·앱 후속 과제로 구현해야 한다.

## 구현

| 위치 | 변경 |
|---|---|
| `packages/schemas/codegen/compat.py` | `referenced_axes()`로 이전 모델의 필드가 디코드하는 축을 계산하고, 그 축의 값 추가를 `BREAKING enum value added to a referenced axis`로 분류. `enum_sample` docstring은 공통 값 선택이 호환성 증거가 아님을 명시 |
| `packages/schemas/codegen/check_compat.sh` | 머리글에 값 추가 판정을 반영. 스크립트 동작은 기존대로 breaking이면 버전 검사를 거쳐 탐침을 건너뛴다 |
| `packages/schemas/README.md` | 알 수 없는 enum 규칙(45행), 버전 표(87행), 탐침 설명(89행)을 새 정책에 맞춤 |
| `packages/schemas/openapi/README.md` | v1 응답 필드가 읽는 축의 값 추가는 major, 새 축·선택 필드 값 추가는 minor이며 fallback이 없음을 명시 |
| `docs/blueprint/proposals/설계검토_결과/02_구현계약.md` | §5 contracts 행의 깨지는 변경 기준과 CI 검사 설명을 갱신(제안 문서) |
| `packages/schemas/codegen/tests/test_compat.py` | 회귀 시험 추가·수정(아래) |
| `packages/schemas/codegen/evidence/` | `refresh_evidence.sh`로 증거 색인·로그 재생성 |

### 회귀 시험

- 이전 모델이 읽는 축(`plan_action`, `criticality`)의 값 추가는 BREAKING.
- 같은 추가에 `0.1.0 → 0.1.1`은 부족하고 `0.1.0 → 0.2.0`이 필요하다(단위 시험과 태그 스크립트 시험).
- 이전 모델이 읽지 않는 축(`sale_status`)의 값 추가와 새 축의 값은 compatible이고 탐침이 실행된다.
- 이전 태그의 Rust 생성물은 새 값이 든 문서를 실제로 거부한다(`unknown variant `zz_new_first``).
  기존 "맨 앞에 삽입해도 compatible" 시험은 탐침이 새 값을 피한다는 것만 증명했으므로,
  공통 값 선택이 호환성 증거가 아님을 밝히는 시험으로 바꿨다.
- 태그 스크립트 시험: 버전을 올리지 않은 참조 축 값 추가는 exit 1, `0.1.1`도 exit 1,
  `0.2.0`은 `compatible with contracts-0.1.0 (breaking, major bumped)`와 함께 탐침을 건너뛴다.
- 세 클라이언트(`ONJ_COMPAT_ALL_CLIENTS=1`)는 compatible 변경(선택 필드 + 비참조 축 값)에서
  태그된 TypeScript·Dart 클라이언트로 문서를 계속 읽는다.

## 실행 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_compat.py -k Diff -k Versions -k Probe -v` | 22개 통과 | [focused-tests.log](focused-tests.log) |
| `ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_compat.py -k all_clients -v` | 2개 통과 | [all-clients.log](all-clients.log) |
| `bash packages/schemas/codegen/check_compat.sh --selftest` | 종료 0, self-test ok | [check-compat-selftest.log](check-compat-selftest.log) |
| `ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 168개 통과 | [schema-codegen-tests.log](schema-codegen-tests.log) |
| `bash packages/schemas/codegen/refresh_evidence.sh` | 종료 0, 증거 색인·로그 6개 재생성 | [evidence-refresh.log](evidence-refresh.log) |
| 로컬 시험 명령(`test_cmd`) 전체 | 종료 0, 약 387초(2039 tools 시험 + 168 schema 시험 포함) | [full-test-command.log](full-test-command.log) |

`packages/schemas` 트리 SHA-256은 `10ca8552794ffebfedc75ef2700f5dd107699d21807d09dc9326b007856d4df5`,
로그 묶음 SHA-256은 `6d3c8a44eca3ae09683894ffa8a5f03f016e0fbc6d468f565f371f38fca13800`이다.

### fix round 1 타임아웃 분석

직전 실행은 900초를 넘겨 종료됐다(991초). 출력은 `tools/tests`의 마지막 줄
`detect:  (of 0)`에서 끊겼고, 그 뒤 `cargo fmt`·`cargo clippy`·`cargo test`가 남아 있었다.
원인은 특정 시험이 멈춘 것이 아니라, 같은 `CARGO_TARGET_DIR`(`/workspace/onjeon-run/shared-target`)을
쓰는 다른 작업 트리의 로컬 시험이 동시에 돌아 Cargo 빌드가 직렬화된 데다, 이 노드의 `cargo test --all`이
`python_codegen_suite_passes`로 schema 시험 168개(약 72–85초)를 다시 실행했기 때문이다.
이번에는 빌드 캐시가 데워진 상태에서 같은 명령을 그대로 다시 실행해 약 387초(6분 27초)에 종료 0을
확인했다(`full-test-command.log`의 마지막 줄 `exit code: 0`). 시험 자체를 느리게 만드는 고리는
발견되지 않았다.

## 한계

- 이 기록은 계약 정책·호환 검사기·문서·시험을 검증한다. 실제 배포된 앱의 계약 범위 관문
  (최소 지원 contracts 판 선언, 서버 오류·갱신 안내)은 구현하지 않았다.
- `contracts-*` 태그가 이 체크아웃에 없어 실제 이전 릴리스 태그와의 비교는 실행하지 못했다.
  태그 스크립트 회귀 시험은 임시 저장소의 합성 `contracts-0.1.0` 태그로 위 동작을 검증한다.
- OpenAPI diff 호환 검사는 여전히 없다. 이번 규칙은 `packages/schemas/json` 스키마와
  생성 클라이언트에 적용된다.
