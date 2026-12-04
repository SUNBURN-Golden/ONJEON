# Decision: `registry_normalize.py:58-59` and `vocabulary.json:197-199` map `reachable` to `archived` for 8 insu

Decided by Claude Sonnet 5.5 xhigh (ONJEON autoloop, 2026-12-04 20:45 KST); reversible.

**Decision:** 8개 보험사의 disclosure_status는 unqueried로 유지하고, URL 접근 사실은 disclosure_access=reachable과 기존 사유에 보존한다. 남은 수정은 어휘 정본의 host_access.reachable.maps_to를 unqueried로 정정하는 것이다.

**Why:** docs/BLUEPRINT.md:202가 이 8건의 표기를 명시한다. insurers.csv 53행을 직접 대조한 결과 접근 확인 8행 모두 unqueried와 보관 전 사유를 담고 있었고 archived는 0행이었다. 정규화기 AccessCodes 회귀 테스트 7건도 통과했다. 남은 불일치는 packages/schemas/vocabulary.json:199의 archived 매핑이며 Rust·TypeScript·Dart 생성물에도 노출된다. 버전만 올려 매핑을 바꾸면 기존 호환성 검사가 거부하는 것도 확인했다. 이 매핑에 한정한 버전 정정, 문서·세 언어 계약 재생성, 접근 결과만으로 archived를 반환하지 않는다는 정본 회귀 테스트까지가 finding의 종료 조건이다.

**Options:** ['unqueried 유지 — 채택. 공시실 접근과 개별 문서 수집을 기존 두 필드로 구분할 수 있다.', 'fetched_not_archived 추가 — 기각. 공시실 응답만으로는 개별 문서의 원본 바이트를 받았다고 판단할 수 없다.']

**Revisit if:** 수집기가 개별 문서의 원본 바이트 수신을 입증하고, 무결성 검사·불변 보관 전 상태를 재시도나 집계에서 별도로 다뤄야 할 때 fetched_not_archived를 재검토한다.
