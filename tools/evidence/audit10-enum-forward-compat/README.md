# audit10-enum-forward-compat evidence

기록일: 2026-12-09. 노드: `audit10-enum-forward-compat` (fix round 3).

## 감리 지적과 수정

### 원래 지적

`packages/schemas/README.md:45`(감리 지적 당시 48행)는 계약 정책이 새 enum 값을 minor로 본다고 적었지만, 생성된
Rust·Dart·TypeScript 클라이언트는 알 수 없는 enum 값을 거부한다. OpenAPI 요청 헤더에는
클라이언트가 지원하는 계약 범위를 선언하는 헤더가 없고(`X-Onjeon-Release-Id` 응답 헤더만 있다),
호환 검사기의 탐침은 새 값이 아닌 이전·새 어휘의 공통 값만 골라 새 값을 읽는지 시험하지 않았다.
그래서 "새 enum 값은 minor"라는 판정과 실제 클라이언트 동작이 모순됐다.

### fix round 2 지적

1. **BLOCKING — OpenAPI 축 누락.** `compat.referenced_axes()`가 `sm.build_model()`만 읽어
   `packages/schemas/openapi/*.yaml`의 타입을 보지 않았다. `sale_status`는 `json/*.schema.json`
   어디에도 없지만 `ProductListItem`의 필수 필드이고(`openapi/public.v1.yaml`),
   `ts-api`의 `parseProductListItem`과 Dart `ProductListItem.fromJson`이 그 값을 거부한다.
   따라서 `sale_status` 값 추가를 compatible로 오판했고, 시험이 그 오판을 고정했다.
2. **NON-BLOCKING — all-clients 증거가 공허했다.** 그 시험이 `sale_status`에 값을 넣었지만
   탐침 문서는 `json/` 루트에서만 만들어져 그 값이 어느 문서에도 나타나지 않았다. 즉 선택 필드
   `note`만 시험했고 enum 값은 시험하지 않았다. 게다가 고른 축은 시험하지 않는 `ts-api`/`dart-api`가
   실제로 디코드하는 축이라 증거 문장과 모순됐다.

### fix round 3 지적과 수정

1. **BLOCKING — 낡은 문서 주장.** `packages/schemas/openapi/README.md` 말미가 아직
   "OpenAPI diff 호환 검사는 없다, `check_compat.sh`는 `json/`만 비교한다"고 적었지만, 같은
   파일 24행과 `compat.py`·`check_compat.sh`는 이미 OpenAPI 컴포넌트·쿼리 구조체를 비교 모델에
   넣는다. 이 문장을 "부분적"으로 고쳐, 구조 비교가 OpenAPI 타입의 삭제·타입/필수 변경과 참조 축
   enum 값 추가를 판정하고, API 응답 필드 삭제를 `/v2`로 강제하는 검사는 후속이라고 적었다.
2. **NON-BLOCKING — 낡은 docstring.** `compat.py`의 `model_of()` 설명에서 self-test mutant를
   `openapi/` 없는 디렉터리 예로 들던 문장을 지웠다. `make_mutant()`가 `openapi/`를 복사하므로
   mutant는 원본과 같은 모델로 읽힌다.
3. **NON-BLOCKING — 정책 문구.** `02_구현계약` §5 contracts 행의 "(`0.x`에서는 minor가 major)"를
   깨지는 변경(major) 쪽으로 옮기고, `packages/schemas/README.md`의 additive 문장은 minor가 아니라
   patch 이상 상향이면 통과한다고 고쳤다(검사는 0.1.1을 허용한다).
4. **NON-BLOCKING — 탐침 범위 정밀도.** 아래 한계에 적듯 all-clients 실행은 구버전이 디코드하는
   축의 새 값을 넣지 않는다(그런 변경은 breaking이라 탐침을 건너뛴다). 참조 축 회귀는 Rust
   생성물의 실제 거부 시험이 증명하고, TS/Dart 태그 실행은 무시되는 필드의 forward-compatible
   문서 읽기를 증명한다. 이번 라운드는 코드 동작을 바꾸지 않았고 문서만 정정했다.

## 결정

[`docs/decisions/audit10-enum-forward-compat.md`](../../../docs/decisions/audit10-enum-forward-compat.md).

- **구버전 필드가 이미 읽는 축에 새 enum 값을 추가하는 것은 깨지는 변경이다.** 생성 클라이언트가
  그 값을 거부하므로 `packages/schemas`(contracts)의 major 변경이고, `0.x`에서는 minor 상향이
  major 상향을 대신한다. 새 축·새 타입·선택 필드 추가와, 구버전 필드가 읽지 않는 축의 값 추가는
  계속 minor다.
- **"구버전 필드"는 `json/` 계약 구조체와 `openapi/` 컴포넌트·쿼리 구조체를 모두 포함한다.**
  두 종류 모두 같은 tagged Rust·Dart·TypeScript 클라이언트에 생성되므로, API 타입만 읽는 축
  (`sale_status`, `acquisition_status`)도 같은 실패를 만든다.
- **조용한 fallback이나 능력 헤더는 넣지 않았다.** 새 보험 상태를 옛 값으로 대신 보여 주는 것은
  `ONJ-AP-V-001`(알 수 없는 enum은 성공으로 처리하지 않음)과 충돌한다. 설치된 앱의 계약 범위
  관문이 필요하면 02 §5의 앱 선언 행을 서버·앱 후속 과제로 구현해야 한다.
- 이번 변경은 스키마 모양과 contracts 버전을 바꾸지 않는다.

## 구현

| 위치 | 변경 |
|---|---|
| `packages/schemas/codegen/compat.py` | `model_of()`가 `openapi/`가 있으면 `openapi_model`로 계약 구조체와 API 컴포넌트·쿼리 구조체를 한 모델로 읽는다(없는 옛 태그는 `json/`만). `referenced_axes()`가 그 모델의 모든 필드를 걷고, 값 추가를 `BREAKING enum value added to a referenced axis`로 분류한다. `make_mutant`도 `openapi/`를 복사한다 |
| `packages/schemas/codegen/check_compat.sh` | 태그에 `packages/schemas/openapi`가 있으면 `git archive` 경로에 넣는다. 없으면 기존처럼 `json/`만 비교한다. 머리글에 API 타입 포함을 명시 |
| `packages/schemas/codegen/tests/test_schemas.py` | `copy_schemas()`가 `openapi/`도 복사해 호환 검사 헬퍼가 실제 트리를 보게 한다 |
| `packages/schemas/codegen/tests/test_compat.py` | API-only 축 회귀 시험, OpenAPI 없는 디렉터리 fallback 시험, `sale_status` 값 추가의 태그 스크립트 실패·major 통과 시험, all-clients 비공허성 시험을 추가·수정 |
| `packages/schemas/README.md` | 버전·탐침 설명과 한계에 OpenAPI 타입 포함 범위, 탐침 문서는 여전히 `json/` 루트만 쓴다는 점을 명시 |
| `packages/schemas/openapi/README.md` | `compat.py`가 이 문서의 구조체를 함께 읽어 API-only 축도 breaking으로 판정한다고 명시 |
| `docs/blueprint/proposals/설계검토_결과/02_구현계약.md` | §5 contracts 행의 "구버전 필드"에 OpenAPI 컴포넌트·쿼리 타입이 포함됨을 명시(제안 문서) |
| `packages/schemas/codegen/evidence/` | `refresh_evidence.sh`로 증거 색인·로그 재생성(트리 해시 `9bfa0c99…`) |

### 회귀 시험

- 이전 모델이 읽는 축(`plan_action`, `criticality`)의 값 추가는 BREAKING.
- **`json/`에 없는 API-only 축(`sale_status`)의 값 추가도 BREAKING**이고, 태그 스크립트에서
  버전을 올리지 않거나 `0.1.1`만 올리면 exit 1, `0.2.0`은 `(breaking, major bumped)`로 탐침을 건너뛴다.
- `referenced_axes(compat.model_of(...))`에 `sale_status`·`acquisition_status`가 들어가고,
  `openapi/`가 없는 디렉터리(옛 태그)는 `json/`만 읽어 `sale_status`를 참조하지 않는다.
- 진짜 비참조 축(`doc_role`)의 값 추가와 새 축의 값은 compatible이고 탐침이 실행된다.
- 이전 태그의 Rust 생성물은 새 값이 든 문서를 실제로 거부한다(`unknown variant `zz_new_first``).
- **all-clients 비공허성:** 새 축을 새 선택 필드에만 쓰면, 탐침 문서가 그 새 값을 실제로 담고
  (`test_probe_document_carries_a_new_value_in_a_new_optional_field`), 태그된 TypeScript·Dart
  클라이언트는 모르는 필드를 무시하고 문서를 계속 읽는다. 이 시험은 enum "관용"이 아니라
  구버전이 디코드하지 않는 필드의 forward-compatible 문서 읽기를 증명한다.
- 태그 스크립트 시험: 버전을 올리지 않은 참조 축 값 추가는 exit 1, `0.1.1`도 exit 1,
  `0.2.0`은 `compatible with contracts-0.1.0 (breaking, major bumped)`와 함께 탐침을 건너뛴다.

## 실행 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_compat.py -k Diff -k Versions -k Probe -v` | 26개 통과 | [focused-tests.log](focused-tests.log) |
| `ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_compat.py -k all_clients -v` | 2개 통과 | [all-clients.log](all-clients.log) |
| `bash packages/schemas/codegen/check_compat.sh --selftest` | 종료 0, self-test ok | [check-compat-selftest.log](check-compat-selftest.log) |
| `ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 174개 통과 | [schema-codegen-tests.log](schema-codegen-tests.log) |
| `cargo test -p onjeon-contracts --locked --offline` | 81개 통과(`python_codegen_suite_passes` 포함) | [cargo-contracts-tests.log](cargo-contracts-tests.log) |
| `bash packages/schemas/codegen/refresh_evidence.sh` | 종료 0, 일반 검사 통과·증거 게시(색인 트리 해시 일치), 마지막 schema suite 174개 통과 | [evidence-refresh.log](evidence-refresh.log) |

`packages/schemas` 트리 SHA-256은 `59d5fc1920a833f491516de2ce373a9ba9566ca1c16847402439c91801247a34`이고,
`packages/schemas/codegen/evidence/EVIDENCE.md`의 트리 해시와 일치한다. `test_evidence.py` 15개가 통과한다.
위 표의 로그는 fix round 3의 현재 트리에서 다시 생성했다.

## 한계

- 이 기록은 계약 정책·호환 검사기·문서·시험을 검증한다. 실제 배포된 앱의 계약 범위 관문
  (최소 지원 contracts 판 선언, 서버 오류·갱신 안내)은 구현하지 않았다.
- `contracts-*` 태그가 이 체크아웃에 없어 실제 이전 릴리스 태그와의 비교는 실행하지 못했다.
  태그 스크립트 회귀 시험은 임시 저장소의 합성 `contracts-0.1.0` 태그로 위 동작을 검증한다.
  합성 태그에는 `openapi/`가 포함되어 `sale_status` 회귀가 태그 경로까지 실행된다.
- 호환 검사의 참조 축 판정과 구조 비교는 `json/`와 `openapi/` 타입을 모두 포함하지만,
  탐침 문서는 여전히 `json/` 루트에서만 만든다. 따라서 `ProductListItem` 같은 API 응답 봉투를
  실제로 역직렬화하는 문서 탐침은 없다. API-only 축의 값 추가는 구조 비교가 breaking으로
  판정해 major 상향 없이는 탐침 전에 실패하므로 이번 감리 지적의 우회 경로는 닫혔다.
- OpenAPI 타입의 요청·쿼리 구조체도 참조 축 집합에 포함한다(보수적). 응답만 읽는 축보다
  더 많은 추가를 breaking으로 볼 수 있지만, 같은 클라이언트에 생성되는 이상 안전한 쪽이다.
- **탐침이 새 enum 값을 실제로 역직렬화하지는 않는다.** 구버전 클라이언트가 이미 디코드하는
  축의 값 추가는 구조 비교가 breaking으로 판정하므로 원래 탐침을 건너뛴다. all-clients 실행이
  새 값을 넣는 곳은 구버전이 무시하는 새 선택 필드뿐이고, 그 시험은 enum 관용이 아니라 forward
  compatible 문서 읽기를 증명한다. 알 수 없는 enum 값 거부의 직접 증거는 태그된 Rust 생성물이
  `criticality.zz_new_first`를 거부하는 시험이다. 태그된 TS/Dart 회귀는 태그된 생성물의 필드
  이름을 바꿔 타입 검사·역직렬화 실패를 확인하는 수준이며, 알 수 없는 enum 값 거부 자체를 따로
  실행하지는 않는다.
