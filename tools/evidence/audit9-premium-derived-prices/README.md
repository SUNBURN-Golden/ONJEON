# audit9-premium-derived-prices evidence

기록일: 2026-12-08. 노드: `audit9-premium-derived-prices` (fix round 1).

## 감리 지적

`PREMIUM_DATA_CONTRACT.md`는 `table_derived`와 연납÷12 표시를 허용하는데 BLUEPRINT §2는
가입금액 비례 환산을 금지했고, `price_basis`에는 연납÷12를 나타내는 코드가 없었다.
`tools/validation_check.py`는 비어 있지 않은 자유 문장 `derivation`이면 어떤 파생 금액도
통과시켰으며, 화면에 표시되지 않으면 임의 금액을 넣어도 검사가 통과했다. fix round 1
리뷰는 결정만 있고 구현·시험이 없다고 지적했다.

## 결정과 구현

결정: [`docs/decisions/audit9-premium-derived-prices.md`](../../../docs/decisions/audit9-premium-derived-prices.md).

- `table_derived`는 §2의 금지(근거 없는 나이 보간·가입금액 비례 환산·다른 비교 기준 합산)에
  대한 좁은 예외다. 공개 요율표·산식 전체와 적용 범위·반올림·할인·구성 규칙을 확보해
  원문 계산을 정확히 재현할 때만 허용하고, 하나라도 비면 미확인/hold다.
- `price_basis`에 코드를 추가하지 않았다. 대신 `derivation_kind` 축을 추가했다:
  `none`, `rate_table_reproduction`, `period_total_over_count`, `annual_over_12`.
- 연납÷12는 `value_state=derived`·`derivation_kind=annual_over_12`·`comparison_eligible=false`로만
  "월평균(연납÷12)"이라 표시한다. `pay_cycle`/`payment_cycle=annual`을 유지하고 월납과
  정렬·합산하지 않는다.
- 표본 `p_sum_m_bundle`은 원문의 3개월 납입보험료 153,870원을 3으로 나눈 월 51,290원이다
  (153,870 = 3 × 51,290, 주계약 50,790 + 특약 500과 교차 확인). 자유 문장 대신
  `derivation.inputs[0].amount_krw=153870`, `count=3`, `result_krw=51290`을 저장한다.

## 정본·스키마·DB

| 위치 | 변경 |
|---|---|
| `packages/schemas/vocabulary.json` | 1.10.0. `derivation_kind` 축과 화면 문구 4종 |
| `docs/blueprint/VOCABULARY.md` | 생성 문서 재생성(51축·275값) |
| `packages/schemas/json/premium_observation.schema.json` | `derivation_kind`, `PremiumDerivation`, `PremiumDerivationInput`, `PremiumDerivationRounding` |
| `packages/schemas/src/checks.rs` | Rust 교차 필드 검사(`chk_premium_derivation_*`) |
| Rust·TypeScript·Dart 생성물 | 재생성(생성물 33개 일치) |
| `infra/db/public/04_premium_derivation.sql` | `vocab_derivation_kind` 도메인, `premium_observation.derivation_kind`·`derivation`, 제약 4개 |
| `tools/validation_check.py` | 자유 문장 예외 제거, 구조화 검증·정수 재계산·화면 라벨 검사 |
| `docs/BLUEPRINT.md` §2 | 좁은 `table_derived` 예외와 연납÷12 표시 규칙, 결정 링크 |
| `docs/blueprint/validation/encoded/kyobo_cancer.json` | `p_sum_m_bundle`을 구조화 파생값으로 정정 |
| `GAP_REPORT.md`·`SCREEN_BINDING.md`·화면 2개 | "원문이 직접 공시" → "공시 예시에서 계산" |

필드 이름은 표현별로 고정했다. 검증 표본(`docs/blueprint/validation/`)은
`amount_krw`, `pay_cycle`, `evidence_refs`를 쓰고, 운영 `PremiumObservation` 스키마는
`raw_amount`, `payment_cycle`, `evidence`를 쓴다. 파생 객체는 양쪽 모두
`kind`, `result_krw`, `inputs[].amount_krw`, `inputs[].evidence_ref`, `count`,
`rounding.{mode,unit_krw}`, `rate_artifact_ref`, `reproduction_record_ref`다.
`derivation.result_krw`는 운영 스키마에서 `raw_amount`, 검증 표본에서 `amount_krw`와 같아야 한다.

## 로그

| 파일 | 명령 | 결과 |
|---|---|---|
| [validation.log](validation.log) | `python3 -I tools/validation_check.py` | 내부 일관성 통과 |
| [validation-selftest.log](validation-selftest.log) | `python3 -I tools/validation_check.py --selftest` | 51개 변조를 의도한 사유로 검출 |
| [focused-tests.log](focused-tests.log) | `target/test-venv/bin/python -m unittest tools.tests.test_audit9_premium_derived_prices -v` | 신규 회귀 시험 20건 통과 |
| [full-tools-tests.log](full-tools-tests.log) | `target/test-venv/bin/python -m unittest discover -s tools/tests -v` | 2,020건 통과, 건너뜀 6(선택 의존성 없음) |
| [contracts-tests.log](contracts-tests.log) | `cargo test --locked --offline -p onjeon-contracts` | 81건 통과, doctest 0 |
| [codegen-check.log](codegen-check.log) | `python3 -I packages/schemas/codegen/gen.py --check` | 생성물 33개 최신 |
| [vocab-check.log](vocab-check.log) | `python3 tools/vocab_check.py` | 51축·275값, 1.9.0 기준판 대비 +1축 +4값 |
| [db-vocab-sync.log](db-vocab-sync.log) | `python3 -I infra/db/public/tests/test_vocab_sync.py` | 21개 도메인 일치, 문제 0 |
| [blueprint-counts.log](blueprint-counts.log) | `python3 -I tools/blueprint_counts.py` | 변조 시험 51, 어휘 축 51 |
| [git-checks.log](git-checks.log) | `git diff --check`·`git status --short` | 공백 오류 없음 |
| [db-constraint-tests-NOT-RUN.log](db-constraint-tests-NOT-RUN.log) | `ONJEON_PG_BIN=/usr/lib/postgresql/17/bin bash infra/db/public/test.sh` | 서버 바이너리(`initdb`·`pg_ctl`)가 없어 NOT RUN. 통과로 계산하지 않음 |

`infra/db/public/test.sh`에는 파생 금액의 구조·결과 일치·자유 문장 거부·요율표 산출물
요건과 02→03→04 업그레이드 시험이 추가되어 있다. 이 환경에는 PostgreSQL 서버 바이너리가
없어(클라이언트 `psql`만 있음) 실제 제약 시험은 실행하지 못했다. 정적 어휘 대조
`db-vocab-sync.log`는 통과했다.

## 범위

이 증거는 설계 검증 표본의 파생 가격 규칙과 checker 회귀만 다룬다. 외부 가격 표시는
여전히 DEC-D-18과 T-KN-09가 막고 있으며, 실제 요율표 재현 파이프라인·DB 적재기 연결은
후속 과제다. 화면 모델은 설계 검증 자료이고 서비스 데이터가 아니다.
