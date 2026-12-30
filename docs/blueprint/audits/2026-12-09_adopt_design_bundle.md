# Audit 10 설계 묶음 채택 범위 — 02는 제안, 09·`tasks.json`은 한정 채택

노드 `audit10-adopt-design-bundle` · 2026-12-09 · 단일 기준 `docs/BLUEPRINT.md`

## 1. 지적

Audit 10 finding은 `tasks.json`, `02_구현계약`, 09_제품목적_대응표가 `docs/blueprint/proposals/…`에 있고 "채택된 정본이 아니다"라고 적혀 있는데 `BLUEPRINT.md` §0.1이 이들을 나열하지 않는다고 지적했다. 그런데 T-CT-* 코드는 02를 근거로 인용한다(`packages/schemas/README.md:3`). 실제로는 ADR-0019가 09와 `tasks.json`을 4순위 하위 계약으로 한정 채택했고, 02만 비정본 제안으로 남아 있었다. 문제는 `packages/schemas/evidence_ref.md:3`이 02를 "정본"이라 부른 것이다.

## 2. 결정과 변경

[Audit 10 결정](../../decisions/audit10-adopt-design-bundle.md): 02를 제안으로 유지하고, 09·`tasks.json`의 ADR-0019 한정 채택을 그대로 둔다. 새 D-21 ADR이나 §0.1 4순위 추가는 하지 않는다. 대신 02를 인용하는 코드 문서가 02를 설계 출처·비정본 제안으로 표시하고, T-CT-* 수락 기준은 ADR-0019로 채택된 `tasks.json`임을 명시한다.

| 위치 | 변경 |
|---|---|
| [`packages/schemas/README.md`](../../../packages/schemas/README.md) | 02를 "검토용 제안, 채택된 정본 아님"으로 표시하고 T-CT-* 수락 기준을 `tasks.json`으로 명시 |
| [`packages/schemas/evidence_ref.md`](../../../packages/schemas/evidence_ref.md) | "정본은 02 §6.1"을 "설계 출처는 02 §6.1(검토용 제안, 채택된 정본 아님)"으로 바꾸고 T-CT-04 수락 기준을 `tasks.json`으로 명시 |
| [`packages/schemas/json/common.schema.json`](../../../packages/schemas/json/common.schema.json) | `EvidenceRef` 설명을 설계 출처·비정본 표기로 수정 |
| [`packages/schemas/src/evidence_ref.rs`](../../../packages/schemas/src/evidence_ref.rs) | 모듈 머리글에 02는 제안이며 ADR-0019는 09·`tasks.json`만 채택했다고 명시 |

`docs/BLUEPRINT.md` §0.1과 `02_구현계약` 머리글은 바꾸지 않았다. 09·`tasks.json`은 4순위 계약으로 남고, 02는 `proposals/`의 비정본 제안으로 남는다.

## 3. 검사

[회귀 시험](../../../tools/tests/test_audit10_adopt_design_bundle.py)이 §0.1 4순위의 09·`tasks.json`·ADR-0019 나열과 02 비나열, 02 머리글의 비정본 표기, ADR-0019의 "09·tasks.json에서 이들을 참조하는 것은 정본 승격이 아니다" 조항, `packages/schemas`의 02 정본 표기 부재를 검사한다. 02를 §0.1에 넣거나 09·`tasks.json`·ADR-0019를 빼거나 옛 "정본은 …02" 문구가 돌아오면 실패한다.

실행 결과: 회귀 시험 12개 통과, `spec_check.py` 기계 48/48·존재 91/91, `blueprint_status.py` 종료 0, `gen.py --check` 생성물 33개 최신, `packages/schemas/codegen/tests` 159개 통과(건너뜀 2개), `tools/tests` 2,039개 통과(건너뜀 6개). 스키마 증거 색인은 트리 SHA-256 `8b5f3dd7e070ab4144361112cbf932617e0686c45e972a955ad58616cf0592c7`로 재생성했다.

이 검사는 문서 위계·표기와 정적 정합성만 본다. 02의 D-08·A-01 미결 결정, 제품 완료 증거, 실제 스키마·엔진 동작을 대신하지 않는다.

[실행 증거](../../../tools/evidence/audit10-adopt-design-bundle/README.md) · [결정](../../decisions/audit10-adopt-design-bundle.md)
