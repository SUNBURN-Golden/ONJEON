# audit9-premium-derived-prices evidence

기록일: 2026-12-09. 노드: `audit9-premium-derived-prices` (fix round 3).

## 감리 지적

`PREMIUM_DATA_CONTRACT.md`는 `table_derived`와 연납÷12 표시를 허용하는데 BLUEPRINT §2는
가입금액 비례 환산을 금지했고, `price_basis`에는 연납÷12를 나타내는 코드가 없었다.
`tools/validation_check.py`는 비어 있지 않은 자유 문장 `derivation`이면 어떤 파생 금액도
통과시켰으며, 화면에 표시되지 않으면 임의 금액을 넣어도 검사가 통과했다. fix round 1
리뷰는 결정만 있고 구현·시험이 없다고 지적했다. fix round 2 리뷰는 (1) 관측 금액에
`price_basis=table_derived`를 붙여도 Rust/DB가 통과시키는 층위 불일치, (2) 나누는 횟수가
원문에 없어도 정확히 나누어떨어지면 통과하는 `period_total_over_count`, (3) DB의
`payment_cycle` NULL·산출물 JSON null/빈 문자열 fail-open, (4) 결정은 허용하는
`table_derived`+`annual_over_12`를 구현이 거부하는 불일치, (5) 요율표 재현 산출물의 실제
검증 부재, (6) `table_derived` 화면의 "공시 예시" 표시를 막지 않는 검사를 지적했다.

## 결정과 구현

결정: [`docs/decisions/audit9-premium-derived-prices.md`](../../../docs/decisions/audit9-premium-derived-prices.md).

- `table_derived`는 §2의 금지(근거 없는 나이 보간·가입금액 비례 환산·다른 비교 기준 합산)에
  대한 좁은 예외다. 공개 요율표·산식 전체와 적용 범위·반올림·할인·구성 규칙을 확보해
  원문 계산을 정확히 재현할 때만 허용하고, 하나라도 비면 미확인/hold다.
- `price_basis`에 코드를 추가하지 않았다. 대신 `derivation_kind` 축을 추가했다:
  `none`, `rate_table_reproduction`, `period_total_over_count`, `annual_over_12`.
- 연납÷12는 `value_state=derived`·`derivation_kind=annual_over_12`·`comparison_eligible=false`로만
  "월평균(연납÷12)"이라 표시한다. `pay_cycle`/`payment_cycle=annual`을 유지하고 월납과
  정렬·합산하지 않는다. 운영 스키마(Rust `check_premium_observation`)와 DB
  `chk_premium_annual_requires_annual_cycle`이 `payment_cycle=annual`을 강제하며, 화면 검사기
  `check_screen`은 관측과 다른 `pay_cycle`(특히 연납÷12를 월납으로 표시)을 거부한다.
- 표본 `p_sum_m_bundle`은 원문의 3개월 납입보험료 153,870원을 3으로 나눈 월 51,290원이다
  (153,870 = 3 × 51,290, 주계약 50,790 + 특약 500과 교차 확인). 자유 문장 대신
  `derivation.inputs[0].amount_krw=153870`, `count=3`, `result_krw=51290`을 저장한다.
- `price_basis=table_derived`는 재현된 금액의 근거 유형이다. `value_state=derived`이고
  `derivation_kind`가 `rate_table_reproduction`이거나, 연납 금액 자체를 요율표로 재현한
  `annual_over_12`일 때만 허용한다. 관측 금액이나 `period_total_over_count`에는 붙일 수
  없다(Rust `chk_premium_table_derived_requires_derivation`와 같은 이름의 DB 제약).
- `period_total_over_count`는 산술 재계산뿐 아니라 `count`와 기간 단위(`개월`/`회`/`년`/`일`/`주`)가
  입력 금액을 인용한 구절에 있는지 확인한다. 정확히 나누어떨어지는 2 같은 미기재 횟수는 거부한다.

## 정본·스키마·DB

| 위치 | 변경 |
|---|---|
| `packages/schemas/vocabulary.json` | 1.10.0. `derivation_kind` 축과 화면 문구 4종 |
| `docs/blueprint/VOCABULARY.md` | 생성 문서 재생성(51축·275값) |
| `packages/schemas/json/premium_observation.schema.json` | `derivation_kind`, `PremiumDerivation`, `PremiumDerivationInput`, `PremiumDerivationRounding` |
| `packages/schemas/src/checks.rs` | Rust 교차 필드 검사(`chk_premium_derivation_*`, 관측 금액의 `table_derived` 거부, `table_derived`+`annual_over_12` 허용) |
| Rust·TypeScript·Dart 생성물 | 재생성(생성물 33개 일치) |
| `infra/db/public/04_premium_derivation.sql` | `vocab_derivation_kind` 도메인, `premium_observation.derivation_kind`·`derivation`, 제약 6개(`chk_premium_table_derived_requires_derivation`, `payment_cycle IS NOT DISTINCT FROM 'annual'`, 산출물 ref의 JSON 타입·비어 있지 않음 포함), 구조 없는 기존 파생 행 업그레이드 거부 |
| `tools/validation_check.py` | 자유 문장 예외 제거, 구조화 검증·정수 재계산·기간 단위 대조·관측 금액의 `table_derived` 거부·`table_derived`+`annual_over_12` 산출물 요건·화면 라벨/납입 주기 검사 |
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
| [validation-selftest.log](validation-selftest.log) | `python3 -I tools/validation_check.py --selftest` | 56개 변조를 의도한 사유로 검출 |
| [focused-tests.log](focused-tests.log) | `target/test-venv/bin/python -m unittest tools.tests.test_audit9_premium_derived_prices -v` | 신규 회귀 시험 27건 통과 |
| [full-tools-tests.log](full-tools-tests.log) | `target/test-venv/bin/python -m unittest discover -s tools/tests -v` | 2,027건 통과, 건너뜀 6(선택 의존성 없음) |
| [contracts-tests.log](contracts-tests.log) | `cargo test --locked --offline -p onjeon-contracts -- --skip python_codegen_suite_passes` | 80건 통과, 1건 제외(Python 모음은 별도 실행), doctest 0 |
| [codegen-check.log](codegen-check.log) | `python3 -I packages/schemas/codegen/gen.py --check` | 생성물 33개 최신 |
| [vocab-check.log](vocab-check.log) | `python3 tools/vocab_check.py` | 51축·275값, 1.9.0 기준판 대비 +1축 +4값 |
| [db-vocab-sync.log](db-vocab-sync.log) | `python3 -I infra/db/public/tests/test_vocab_sync.py` | 21개 도메인 일치, 문제 0 |
| [blueprint-counts.log](blueprint-counts.log) | `python3 -I tools/blueprint_counts.py` | 변조 시험 56, 어휘 축 51 |
| [git-checks.log](git-checks.log) | `git diff --check`·`git status --short` | 공백 오류 없음 |
| [db-constraint-tests.log](db-constraint-tests.log) | `ONJEON_PG_BIN=/tmp/pgdl/root/usr/lib/postgresql/17/bin bash infra/db/public/test.sh` | PostgreSQL 17.12 임시 클러스터에서 190건 통과. 04 업그레이드 거부·연납÷12 월납/NULL 거부·관측 금액의 table_derived 거부·산출물 null/빈 문자열 거부 포함 |

`infra/db/public/test.sh`에는 파생 금액의 구조·결과 일치·자유 문장 거부·요율표 산출물
요건, 연납÷12의 `payment_cycle=annual`(NULL fail-closed) 요건, 관측 금액의
`table_derived` 거부, `table_derived`+`annual_over_12` 산출물 요건, 02→03→04 업그레이드
시험이 추가되어 있다. fix round 3에서는 Debian `postgresql-17` 패키지를 `/tmp`에 풀어
임시 클러스터를 띄우고 `db-constraint-tests.log`로 실제 실행 결과를 남겼다(통과 190,
실패 0). 이전 라운드의 NOT RUN 기록은 통과로 계산하지 않으며 삭제했다.

## 범위와 남은 한계

이 증거는 설계 검증 표본의 파생 가격 규칙과 checker 회귀만 다룬다. 외부 가격 표시는
여전히 DEC-D-18과 T-KN-09가 막고 있으며, 실제 요율표 재현 파이프라인·DB 적재기 연결은
후속 과제다. 화면 모델은 설계 검증 자료이고 서비스 데이터가 아니다.

`rate_table_reproduction`의 재현은 아직 **구조적으로만** 검사한다. 계약·DB는 비어 있지 않은
`rate_artifact_ref`·`reproduction_record_ref`를 요구하고 checker는 그 존재를 확인하지만,
참조된 요율표를 풀어 `result_krw`를 다시 계산하지는 않는다. 산출물 해석과 재계산은
T-KN-09의 재현 하네스 몫이며, 그 전에는 `table_derived`를 설계 검증 자료 밖에 표시하지
않는다. 어떤 시험도 재현 자체가 실행됐다고 주장하지 않는다.
