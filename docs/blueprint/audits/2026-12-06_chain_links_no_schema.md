# Audit 9 · §5.2 근거 사슬 공유 계약

ClauseOccurrence, DocumentSegment, RawAsset, SourceObservation, TermsEdition과 Rule을 JSON Schema 및 Rust·TypeScript·Dart 타입으로 정의했다. 규칙 표현식은 기존 엔진 로더가 검증한다. 평가의 근거는 공유 `EvidenceRef` 문법을 사용하며, 규칙에 경로별 근거가 있으면 해당 trace 노드가 `evidence_ref`로 반환한다. 주장 ID `a:<ulid>`와 참조 `assertion:<ulid>`는 같은 ULID로 조인한다. [BLUEPRINT §5.2](../../BLUEPRINT.md#52-근거-사슬) · [참조 계약](../../../packages/schemas/evidence_ref.md)

공유 검증기는 검증된 릴리스·원본 보관 레코드와 규칙 파일을 받아 전체 조인을 검사한다. 엔진 로더가 같은 파일에서 계산한 바이트 SHA-256은 manifest의 규칙 경로에, 정규화 내용 SHA-256은 평가에 대조한다. 현행 승인 주장과 조항의 페이지·좌표, 구획과 현행 `realizes`, 판 동일성, 전체 원본 해시, 관측·출처를 연결한다. 시나리오 어댑터는 참조 문법과 평가 내부 소속을 검사한다. 실제 공시에서 생성한 레코드를 소비자 화면까지 연결하고 원문 인용을 재현하는 시험은 P14의 출시 조건으로 남아 있다. [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)

| 검증 | 실행 근거 |
|---|---|
| 전체 조인 | `cargo test -p onjeon-contracts --locked --offline --test evidence_chain`. 실제 엔진으로 합성 규칙을 평가하고 승인 레코드·원본 관측까지 추적한다. 릴리스·규칙 해시, 주장 ID·검수·범위, 조항·좌표, 구획·판, 원본·관측·출처를 각각 변조하거나 제거해 거부를 확인했다. |
| 평가 trace | `cargo test -p onjeon-rules-engine --locked --offline --test trace_evidence`. 두 로드 진입점의 경로·참조 소속 검사, 참·거짓·모름과 흡수된 오류, 주석이 없는 이전 규칙의 직렬화, 해시 반영을 확인했다. |
| 시나리오 어댑터 | `cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline`. 정식 근거의 직렬화와 지역 ID를 넣은 trace 거부를 확인했다. |
| 공유 타입과 회귀 | Rust 작업 공간, 생성물 최신성, Rust·TS·Dart 계약 빌드와 픽스처, 계약 Python·도구 시험, 호환성 자체 시험을 실행했다. [공유 계약 실행 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md) |
| 계약 버전 | 이 노드의 편집 범위에 루트 `Cargo.lock`이 없어 계약 버전은 `0.1.0`이다. 현재 브랜치의 시작점과 구조를 비교하면 `EvaluationResult.evidence_refs`의 패턴 강화는 호환 변경이 아니며 선택 trace 필드와 신규 타입은 추가 변경이다. 계약 패키지를 태그로 배포하기 전 0.x의 minor 상향이 필요하다. 이전 `contracts-*` 태그는 이 체크아웃에 없다. |

이전 엔진 픽스처의 지역 ID는 평가 재현을 위해 보존한다. 릴리스 근거 검증에는 정식 참조와 고정된 레코드가 필요하다.

별도 실행에서 엔진 키 순서 시험 2개, 온톨로지 실행기 4개, docproc 공유 식별자 검사 5개, 데몬 실행기 84개, Compose 정적 검사 41개가 통과했다. 이 호스트에는 Docker 데몬이 없어 Compose 라이브 시험 실행 기록은 없다.

## 1차 재검토

- `evidence_chain` 회귀 시험에서 기존 manifest에 규칙 금액만 바꿔 다시 실행한 평가, 다른 파일 경로, 정규화 내용은 같지만 원본 바이트가 다른 파일을 각각 거부했다.
- 같은 약관 판이 다른 구획을 통해 확정된 경우에도, 해당 릴리스에서 `realizes`를 대체한 정정 행이 고정되면 이전 승인을 거부했다. 정정 행이 없는 과거 릴리스는 재현했고 현행 승인이 붙은 새 행을 인정했다. 대체된 담보 C0 주장도 규칙 근거에서 제외했다.
- `sources.csv`의 75개 ID 모두 관측 참조와 왕복했고 `klia_member` 레코드를 원장에 조인했다. 관측 참조에 대응하지 않는 다른 원장 항목과 다른 이름 공간을 거부했다. Rust 수집기·Python 스풀·Python 보관 회귀 시험은 `homepage_life-abl`처럼 하이픈을 가진 원장 ID를 보존했다.
- 릴리스 K9는 열린 상태다. 승인 C0 주장을 고정한 릴리스에서 그 주장의 basis 조항을 직접 인용하면 K9가 통과하고 `assertion:<ulid>`를 인용하면 K9가 위반을 반환했다. 검증기 파일은 이 노드의 편집 허용 경로 밖에 있다. [Rust K9 검사](../../../packages/ontology/src/check.rs#L308)
