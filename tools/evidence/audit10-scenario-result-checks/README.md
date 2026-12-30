# audit10-scenario-result-checks evidence

기록일: 2026-12-09. 노드: `audit10-scenario-result-checks`. 기준 커밋 `d347bec138128b24b06d14eb1cc72c736b317ef1`.

## 감리 지적과 수정

### 원래 지적

`packages/schemas/src/checks.rs`의 `check_scenario_result`는 `blocked_by`가 있으면
`evaluation`·`explain`이 없다는 한 방향만 검사했다. 그래서 `evaluation` 없이
`explain.amounts`와 `display_status=confirmed`를 실은 결과가 통과했고,
`display_status`를 `payout.kind`에, `evaluation.release_id`를 결과의 `release_id`에
묶는 규칙이 없었다. `release_id=null`이 fixture 전용이라는 것은
`evaluation_result.schema.json`의 설명뿐이었고, `evidence_refs`에는 최소 개수가
없었다.

### 수정

1. **explain은 엔진 결과에 붙고 금액마다 출처가 있다.** `evaluation` 없이
   `explain`이 있으면 `explain_requires_evaluation`, `explain.amounts`가
   `scenario:`·`premium:`·`candidate:`·`clause:` 출처 문법을 어기면
   `explain_amount_has_source`를 낸다. 02 §2.5의 "계산 없음" hold처럼 엔진 호출
   없이도 유효한 결과가 있으므로 `blocked_by`가 비었다는 이유만으로 엔진 결과를
   요구하지는 않는다.
2. **표시 상태를 payout에 묶는다.** `display_status=confirmed`는 엔진 결과가 있고
   payout이 `undetermined`가 아니며 payable이면 금액이 `unknown`이 아닐 것을
   요구한다(`confirmed_requires_determined_payout`). 확인된 미적용
   `display_status=not_applicable`은 엔진 결과가 있고 `payout.kind=not_payable`이어야
   한다(`not_applicable_requires_not_payable`). `input_missing`·`data_missing`·
   `under_review`·`hold`는 다른 축에서 파생되므로 payout만으로 묶지 않는다.
3. **릴리스 ID를 연결한다.** `evaluation.release_id`가 있으면 결과가 echo한
   `release_id`와 같아야 한다(`evaluation_release_matches_result`).
4. **fixture 전용 release_id를 강제한다.** `publication_state`가 있는 결과에서는
   기존 `release_matches_publication_state`가 `fixture_only ↔ release_id=null`을
   강제한다. `publication_state`를 생략한 이전 엔진 빌드 결과는 두 값을 대조할 수
   없어 스키마 설명에 호환 경로로 명시했다(아래 한계).
5. **릴리스에 속한 결과는 근거를 인용한다.** `release_id`가 있거나
   `publication_state`가 candidate·released이면 `evidence_refs`가 비어 있지 않아야
   한다(`evidence_refs_required_for_publishable_rule`). fixture_only는 규칙 로더가
   빈 근거 목록을 허용하므로 계속 빈 목록을 허용한다. 그래서 스키마에 무조건
   `minItems: 1`을 걸지 않고 조건 검사를 쓴다.

`packages/schemas/json/scenario_result.schema.json`과
`packages/schemas/json/evaluation_result.schema.json`의 `x-onjeon-invariants`와
필드 설명에 같은 규칙을 적었고, `packages/schemas/README.md`의 교차 필드·버전
설명을 갱신했다. 생성물은 `bash packages/schemas/codegen/gen.sh`로 다시 만들었다.

## 회귀 시험

`packages/schemas/src/tests.rs`에 네 시험을 추가했다.

- `explain_needs_an_engine_result_and_amounts_need_sources`: 엔진 결과 없는
  hold는 통과하고, explain을 더하면 `explain_requires_evaluation`, 출처가 틀린
  explain 금액은 `explain_amount_has_source`로 거부한다.
- `scenario_display_status_matches_the_payout`: 확인된 payable은 통과하고,
  unknown payable 금액·undetermined·엔진 결과 없음은 `confirmed`에서 거부한다.
  `not_applicable`은 payable 또는 엔진 결과 없음에서 거부되고 not_payable에서
  통과한다.
- `scenario_evaluation_release_matches_the_echoed_release`: 이전 모양
  (`publication_state` 없음)에서도 같은 release는 통과하고 다른 release는 거부한다.
- `publishable_evaluation_needs_evidence_refs`: fixture_only의 빈 목록은
  통과하고, candidate와 릴리스가 있는 legacy 결과의 빈 목록은 거부한다.

기존 픽스처(`ScenarioResult.evaluated`, `.zero_denominator`, `.blocked`,
`EvaluationResult.payable`, `.undetermined`)와 시나리오 API 시험은 새 검사를
통과한다.

## 실행 결과

| 실행 | 결과 | 로그 |
|---|---|---|
| `cargo test -p onjeon-contracts --locked --offline` | 85개 통과 | [cargo-contracts-tests.log](cargo-contracts-tests.log) |
| `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api` | 4개 통과 | [scenario-api-tests.log](scenario-api-tests.log) |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 174개 통과, 2개 건너뜀 | [schema-codegen-tests.log](schema-codegen-tests.log) |
| `bash packages/schemas/codegen/gen.sh --check` | 생성물 33개 최신 | [gen-check.log](gen-check.log) |
| `bash packages/schemas/codegen/refresh_evidence.sh` | 공유 계약 색인·로그 재생성·게시. `packages/schemas` 트리 sha256 `72a311b172c602b73e815ce76418b3f2b2819d093ddb93e2ae7a6bb293bd236c`, 174개 통과 | [EVIDENCE.md](../../../packages/schemas/codegen/evidence/EVIDENCE.md) |

`refresh_evidence.sh`는 Rust 형식·Clippy·전체 작업 공간 시험, TypeScript·Dart 계약
빌드, 도구 Python 시험을 포함한다. 재생성 뒤 `packages/schemas`의 증거 트리 해시가
색인과 일치함을 `test_evidence.py`가 확인했다.

## 한계

- `publication_state`를 생략한 이전 엔진 빌드 결과는 응답만으로
  fixture/release 조합을 재증명할 수 없다. 생성 당시 규칙 로더가
  `fixture_only ⇒ release_id=null`과 publishable ⇒ release_id·evidence를
  강제했다는 전제로 통과시키며, 이 전제는 엔진 로더 시험이 담당한다.
- 이 검사는 한 응답 안의 교차 필드 규칙이다. DB 제약(T-CT-05), 릴리스
  빌더(T-KN-07), 실제 서비스 경계의 적용을 대체하지 않는다.
- `display_status`의 네 상태(`input_missing`·`data_missing`·`under_review`·`hold`)는
  누락 입력·원문 미확보·검수 대기·사용 제한 같은 다른 축에서 파생되므로
  `payout.kind`만으로 결정하지 않았다.
