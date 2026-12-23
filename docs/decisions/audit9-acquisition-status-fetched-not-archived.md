# Audit 9 공시 URL 접근과 원문 확보 상태

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-04 20:45 KST); reversible.

**결정**　공시 URL에 접근한 보험사 8곳은 `disclosure_access=reachable`, `disclosure_status=unqueried`와 보관 전 사유를 유지한다. 어휘 1.9.1에서 `host_access.reachable.maps_to`를 `unqueried`로 정정한다.

**근거**　보험사 원장 53행에서 접근이 확인된 8행 모두 원문 무결성 검사·불변 보관 전이라는 사유를 담고 있으며 `archived`는 0행이다. BLUEPRINT §7.1과 P02는 실제 원문 확보를 완료 증거로 요구한다. [기관 원장](../../data/registry/insurers.csv) · [BLUEPRINT §7.1](../BLUEPRINT.md#71-범위) · [P02 제품 목적 대응표](../blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)

**검증**　정본 매핑을 직접 읽는 회귀 시험은 1.9.0에서 `archived`를 검출했다. 1.9.1에서는 `reachable`의 대응값과 모든 호스트 접근 결과가 원문 보관을 주장하는지 검사한다. Rust·TypeScript·Dart 생성물의 메타데이터는 같은 정본과 대조한다. [원장 회귀 시험](../../tools/tests/test_registry_normalize.py) · [버전 호환 회귀 시험](../../tools/tests/test_vocab_check.py) · [생성 어휘표](../blueprint/VOCABULARY.md#host_access-호스트-접근-결과) · [계약 검증 결과](../../packages/schemas/codegen/evidence/EVIDENCE.md)

**재검토 조건**　수집기가 개별 문서의 원본 바이트 수신을 입증하고, 무결성 검사·불변 보관 전 상태를 재시도나 집계에서 별도로 다뤄야 할 때 `fetched_not_archived` 추가를 재검토한다.
