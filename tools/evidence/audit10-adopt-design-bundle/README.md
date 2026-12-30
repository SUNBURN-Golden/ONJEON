# Audit 10 설계 묶음 채택 범위 — 02는 제안, 09·tasks.json은 한정 채택

노드 `audit10-adopt-design-bundle` · 2026-12-09 · 정적 문서·권위 표기 검증 기록

이 기록은 **문서 위계와 표기**를 검증한다. 02_구현계약의 미결 설계 결정(D-08 판단 기준 적용 관문, A-01 문구), 제품 완료 증거, 스키마·엔진 동작을 바꾸지 않는다. P01~P20 행과 T-OP-08 완료 판정은 계속 09의 실제 완료 증거를 따른다.

## 1. 지적과 결정

지적: `tasks.json`, `02_구현계약`, 09 대응표가 `docs/blueprint/proposals/…`에 있고 "채택된 정본이 아니다"라고 적혀 있는데, `BLUEPRINT.md` §0.1은 이들을 나열하지 않는다. 그런데 T-CT-* 코드는 02를 근거로 인용한다(`packages/schemas/README.md:3`).

결정: [Audit 10 결정](../../../docs/decisions/audit10-adopt-design-bundle.md)은 09와 `tasks.json`을 ADR-0019의 한정 채택 그대로 두고, 02는 제안으로 유지한다. 새 D-21 ADR이나 §0.1 4순위 추가는 하지 않는다. 대신 02를 인용하는 `packages/schemas` 문구가 02를 "정본"이라 부르지 않게 하고, T-CT-* 수락 기준은 ADR-0019로 채택된 `tasks.json`임을 명시한다. 이 경계를 회귀 시험이 고정한다.

## 2. 변경

| 위치 | 변경 |
|---|---|
| [packages/schemas/README.md](../../../packages/schemas/README.md) | `02_구현계약`을 "검토용 제안, 채택된 정본 아님"인 설계 출처로 표시하고, T-CT-* 수락 기준을 ADR-0019로 한정 채택된 `tasks.json`으로 명시 |
| [packages/schemas/evidence_ref.md](../../../packages/schemas/evidence_ref.md) | "정본은 02 §6.1" 문구를 "문법의 설계 출처는 02 §6.1(검토용 제안, 채택된 정본 아님)"으로 바꾸고 T-CT-04 수락 기준을 `tasks.json`으로 명시 |
| [packages/schemas/json/common.schema.json](../../../packages/schemas/json/common.schema.json) | `EvidenceRef` 설명을 설계 출처·비정본 표기로 수정 |
| [packages/schemas/src/evidence_ref.rs](../../../packages/schemas/src/evidence_ref.rs) | 모듈 머리글에 02는 제안이며 ADR-0019는 09·`tasks.json`만 채택했다고 명시 |

`docs/BLUEPRINT.md` §0.1과 `02_구현계약`은 바꾸지 않았다. 즉 09·`tasks.json`은 4순위 계약으로 남고, 02는 `proposals/`의 비정본 제안으로 남는다.

## 3. 회귀 시험

[`tools/tests/test_audit10_adopt_design_bundle.py`](../../tests/test_audit10_adopt_design_bundle.py)가 다음을 검사한다.

- §0.1 4순위가 09_제품목적_대응표·`tasks.json`·ADR-0019를 나열하고 02_구현계약은 나열하지 않는다. 02를 4순위에 넣거나 09·`tasks.json`·ADR-0019를 빼면 실패한다.
- 02 머리글이 여전히 "채택된 정본이 아니다"다.
- ADR-0019에 "09·tasks.json에서 이들을 참조하는 것은 정본 승격이 아니다" 조항과 D-21 경로가 있다.
- `packages/schemas` 문서·스키마 설명·Rust 머리글이 02를 정본이라 부르지 않고, 수락 기준 `tasks.json`을 가리킨다. "정본은 …02_구현계약" 형태의 옛 문구를 잡는 가드를 별도로 시험한다.

## 4. 실행 결과

전체 출력은 아래 로그에 있다.

| 실행 | 결과 | 로그 |
|---|---|---|
| `python3 -m unittest tools.tests.test_audit10_adopt_design_bundle -v` | 12개 통과 | [focused-tests.log](focused-tests.log) |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 종료 0, 기계 48/48·존재 91/91 | [spec-check.log](spec-check.log) |
| `python3 -I tools/blueprint_status.py` | 종료 0, ADR/DEC 45개 색인 최신 | [blueprint-status.log](blueprint-status.log) |
| `bash packages/schemas/codegen/gen.sh --check` | 생성물 33개 최신 | [codegen-check.log](codegen-check.log) |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests` | 159개 통과(건너뜀 2개) | [schema-codegen-tests.log](schema-codegen-tests.log) |
| `python3 -m unittest discover -s tools/tests` | 2,039개 통과(건너뜀 6개) | [full-tools-tests.log](full-tools-tests.log) |

`packages/schemas`의 트리 해시가 바뀌었으므로 [스키마 증거 색인](../../../packages/schemas/codegen/evidence/EVIDENCE.md)을 `bash packages/schemas/codegen/refresh_evidence.sh`로 재생성했다. 트리 SHA-256 `8b5f3dd7e070ab4144361112cbf932617e0686c45e972a955ad58616cf0592c7`, 로그 묶음 SHA-256 `41537e4a6b3208111d68bdb8d852f8364d3d17360ed94356bc3637b8d591727c`다. 스키마 동작·생성물은 바뀌지 않았다.

## 5. 해석 제한

- 이 기록은 문서 위계·표기와 정적 시험만 검증한다. 02의 §1.5 D-08 관문, §1.6 A-01 문구, §6.1 열린 항목의 실제 결정을 대신하지 않는다.
- 02를 정본으로 승격하려면 여전히 D-21 경로(새 ADR)와 작성 계열 밖 독립 리뷰가 필요하다. 이 노드는 그 경로를 열지 않았다.
- 스키마 증거 재생성은 문서 설명 변경 뒤 생성물·시험이 최신임을 확인한 것이며, 실제 데이터·서비스 동작 증거가 아니다.
