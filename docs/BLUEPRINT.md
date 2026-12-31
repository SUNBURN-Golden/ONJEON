# 온전 설계도 (Blueprint) v1.0

2026-10-09 최초 작성·채택(ADR-0011) | 2026-12-31 현황 갱신(§7·§8·§9·§11 원시 가격 보존 및 비교 자격) | 이 문서가 구현의 단일 기준이다.

## 0. 이 문서의 역할

구현이 산으로 가지 않게 하는 기준선이다. 무엇을 왜 만들고, 무엇을 만들지 않으며, 어떤 순서와 관문으로 만드는지를 한곳에 고정한다.

### 0.1 문서 위계

| 순위 | 문서 | 역할 |
|---|---|---|
| 1 | `docs/PRINCIPLES.md` | 불변 원칙. 바꾸려면 ADR과 제품 책임자 승인 |
| 2 | **이 문서** | 목적, 범위, 계층, 공유 계약, 불변식, 순서, 관문 |
| 3 | `docs/decisions/` 중 이 문서 이후의 ADR | 이 문서를 바꾸는 유일한 경로 |
| 4 | 계약 문서 | `docs/data/*`, `docs/design/CONSUMER_FLOW_SPEC.md`, 각 상세 부록, [09_제품목적_대응표](blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)·[tasks.json](blueprint/proposals/설계검토_결과/tasks.json)의 제품 완료·작업 실행 계약(ADR-0019) |
| 5 | 배경 문서 | 마스터플랜 v0.3, 제3부, 평가서. 근거와 상세 논의 |

아래 순위 문서가 위 순위와 충돌하면 위를 따르고, 아래 문서를 고치는 PR을 낸다. 사용자의 명시적 최신 결정은 문서보다 우선한다. 구현자가 임의로 결정을 바꾸지 않으며, 사용자 결정과 설계 변경은 ADR 및 이 문서 §7에 반영해 추적한다.

`docs/decisions/DEC-*.md`는 실데이터 사용·정본 변경 등의 결정·위임 범위·조건·상태를 남기는 **결정 게이트 기록**이며, [결정 원장 §3](blueprint/DECISIONS.md#3-구현-전-미정-사항과-차단-범위)의 §3.1에는 전체 기록을 상태와 함께 색인한다. DEC 기록은 설계도를 변경하는 ADR을 대신하지 않는다.

확정 방향은 `BP-D-xx`, 작업 묶음의 결정은 `D-xx`로 참조한다. 같은 번호 02~18의 주제와 결정 원문, 작업 게이트의 등록 기준은 ID 구분표에서 확인한다. [결정 원장 §1.2](blueprint/DECISIONS.md#decision-id-namespaces).

[ADR-0019](decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md)는 09·tasks.json을 이 설계도 하위 계약으로 한정 채택한다. 기존 `proposals/` 경로는 유지한다. 09는 제품 완료 증거 기준, tasks.json은 데몬 작업 소스와 개별 수락 기준이다. 상위 계약과 충돌하면 상위를 따르며, 참조된 제안·온톨로지와 묶음 전체를 일괄 채택하지 않는다. `daemon_rules.json`은 실행 기준만 유지하고, `common_done_criteria`는 `non_binding_until_adopted`로 남는다.

### 0.2 이 문서에 쓰는 기호

- **A** 정보 비대칭(§1), **Q** 소비자 질문(§3), **L** 시스템 계층(§4), **I** 설계 불변식(§8), **M** 마일스톤(§9).
- 모든 PR은 자신이 어느 A·Q·L·I·M에 해당하는지 밝힌다(§10).

---

## 1. 북극성: 보험상품시장의 정보 비대칭 해소

판매하는 쪽은 알고 사는 쪽은 모르는 것을 소비자 쪽으로 옮긴다. 온전은 공개돼 있지만 흩어지고 읽기 어려운 보험 정보를 모아, 소비자가 판매자의 설명 없이도 확인하고 판단하게 한다.

| ID | 비대칭 | 판매 쪽이 아는 것 | 소비자가 보통 아는 것 | 온전의 해소 수단 | 측정 |
|---|---|---|---|---|---|
| A1 | 보장 내용 | 약관 전체와 정의 | 상품명, 요약 문구 | 원문 수집, 라벨링, 근거가 연결된 쉬운 설명 | 핵심 보장을 맞게 설명한 비율 |
| A2 | 지급 제한 | 면책·감액·제외·한도·종료 | 거의 모름 | 불리 조건 라벨, 보장과 같은 자리에 표시 | 제한 조건을 스스로 찾은 비율 |
| A3 | 상품 간 차이 | 같은 이름, 다른 정의 | 이름이 같으면 같다고 여김 | 동일 비교축의 담보 비교 | 차이를 정확히 짚은 비율 |
| A4 | 가격과 그 조건 | 가격이 어떤 조건의 값인지 | 숫자 하나 | 가격을 조건·특약 구성·기준일과 함께 수집·표시 | 공개 가격과 개인 가격을 구별한 비율 |
| A5 | 내 계약의 실제 의미 | 내 계약 담보의 작동 방식 | 증권의 담보명 | 가입내역 PDF → 계약 트윈 → 만약에 | 내 계약의 지급 조건을 설명한 비율 |
| A6 | 변경의 득실 | 갈아타거나 더할 때 잃는 것 | 새로 얻는 것만 들음 | 두 안 비교: 추가·줄어드는 것·그대로·비용과 미확인 | 줄어드는 것을 하나 이상 말한 비율 |
| A7 | 판매 설명의 검증(후속) | 제안서가 무엇을 뺐는지 | 설명을 믿을 수밖에 없음 | 받은 제안서와 원문 대조 | 스켈레톤 |

### 1.1 기반과 응용 (ADR-0018)

온전은 전 보험상품의 정보를 지속적으로 발견·수집·보존·구조화·검증·갱신하고, 이를 설명·비교·계산에 사용할 수 있게 제공하는 **독립 기반**(온전 보험 데이터·지식 기반: 수집·데이터 + 지식·온톨로지 + 트윈·계산)을 만든다. 소비자 앱은 그 기반을 사용하는 첫 응용 서비스다. 독립은 내부 구조의 분리이고, 지식 기반은 온전 내부 전용이다. 상품 트윈(판매본, 사용자 없이 존재)과 개인 계약 트윈(비공개 영역, 상품 트윈 참조), 시나리오 계산(지급 보증 아님)을 구분한다.

규칙: **A1~A7 중 하나에 연결되지 않는 기능은 만들지 않는다.**

반대 규칙: **새로운 비대칭을 만들지 않는다.** 근거 없는 점수, 0원으로 둔갑한 미확인, 추정 가격처럼 확실해 보이는 불확실은 소비자를 다시 모르는 쪽에 둔다. 그래서 §2와 §8이 있다.

## 2. 하지 않을 것

| 하지 않을 것 | 이유 |
|---|---|
| 첫 출시의 상품 판매·중개·가입 대행·리드 판매 | 상담·사업 기능은 후속 검토 범위이며 영구 폐지 결정으로 확대하지 않음 |
| 광고비·수수료·전환율이 순위·추천·노출에 영향 | 불변 원칙 1 |
| 건강 점수, 보장 점수, 근거 없는 충족률·채움 게이지 | 확실해 보이는 가짜 정보 |
| 미확인을 0원·없음·거짓으로 처리 | 불변 원칙 3 |
| 가격의 연령 보간, 가입금액 비례 환산, 다른 비교 기준 가격 합산 | 가격 비대칭을 숨김 |
| AI 자유 문장이 금액·지급 여부를 결정 | 불변 원칙 7 |
| 개인 인수 결과·실견적 흉내 | 공개 정보로 알 수 없는 것 |
| 건강정보의 광고·설계사 순위 활용, DNA 파생정보의 보험사·설계사 전달 | 불변 원칙 8. 별도 동의·조건 검토가 필요한 외부 AI 처리는 별도 경계 |
| "전문가 검수" 표기 | 사람 검수가 없다(ADR-0006) |
| 특정 보험사에 대한 평가어 | 사실만 보여준다 |

가격 금지의 범위: 위 "가격의 연령 보간, 가입금액 비례 환산, 다른 비교 기준 가격 합산"은 근거 없는 변환을 금지한다. 공개 요율표·산식 전체와 적용 범위·반올림·할인·구성 규칙을 확보해 원문 계산을 정확히 재현하는 `price_basis=table_derived`만 좁은 예외이며, 재현에 필요한 규칙이 하나라도 비면 가격은 미확인 또는 hold다. `price_basis=table_derived`는 `value_state=derived`이고 `derivation_kind`가 `rate_table_reproduction`이거나, 연납 금액 자체를 요율표로 재현한 `annual_over_12`일 때만 쓰며 두 경우 모두 요율·재현 산출물 근거를 요구한다. 관측 금액이나 `period_total_over_count`에는 붙일 수 없다. 파생 여부는 `price_basis`와 별개인 `derivation_kind` 축(`none`, `rate_table_reproduction`, `period_total_over_count`, `annual_over_12`)으로 기록하고, 입력 금액·결과·횟수·반올림을 재현할 수 없으면 표시하지 않는다. `period_total_over_count`는 나눈 횟수와 기간 단위가 인용 문구에 있어야 하며, 정확히 나누어떨어져도 원문이 말하지 않은 횟수는 인정하지 않는다. 연납÷12는 `payment_cycle=annual`인 연납 관측에서만 `derivation_kind=annual_over_12`·`value_state=derived`·`comparison_eligible=false`로 "월평균(연납÷12)"이라 표시하며, 월납으로 저장·표시·정렬·합산하지 않는다. 실제 요율표 재현 산출물의 확인·재계산은 T-KN-09 전까지 남아 있으며, 그 전에는 `table_derived` 가격을 설계 검증 자료 밖에 표시하지 않는다. [Audit 9 결정](decisions/audit9-premium-derived-prices.md)

## 3. 소비자 질문, 화면, 데이터

| ID | 소비자 질문 | 비대칭 | 주 화면 | 필요한 계약 객체 |
|---|---|---|---|---|
| Q1 | 이 담보는 무엇을 보장하나? | A1 | 담보 상세, 홈 | CoverageOccurrence, FieldAssertion, 설명 템플릿 |
| Q2 | 언제 못 받나? | A2 | 담보 상세 | FieldAssertion(제약 축), 불리 조건 라벨 |
| Q3 | 다른 상품과 무엇이 다른가? | A3 | 같은 담보 비교 | 비교축, CoverageOccurrence 여럿 |
| Q4 | 얼마이고, 어떤 조건의 가격인가? | A4 | 내 설계, 상품 행 | PremiumObservation, 비교 기준 |
| Q5 | 내 계약은 실제로 무엇을 하나? | A5 | 홈, 계약 상세, 만약에 | PersonalPolicy, Rule, EvaluationResult |
| Q6 | 바꾸면 무엇을 얻고 잃나? | A6 | 내 설계, 두 안 비교 | PlanView, 차이 항목 |
| Q7 | 이 숫자는 어디서 왔나? | 전체 | 증거 보기 | 근거 사슬(§5.2) |

내 설계 탭의 시각 기준은 `docs/design/assets/selected-my-plan.png`다(ADR-0010). 동작은 `CONSUMER_FLOW_SPEC.md`, 치수·조작 세부는 `화면_조작_설계서.md`가 정한다.

| 위치 | 확정 문구 | 근거 |
|---|---|---|
| 내 설계 보조문 | 예산 안에서 보장과 조건을 비교하세요 | CONSUMER_FLOW_SPEC §2 |

이 문구는 §10 규칙 5에 따라 확정이며, `docs/design/화면_조작_설계서.md` §10의 보조문 행과 §13의 보조문 열린 항목을 대체한다. 부록의 시안 문구와 P0 결정 대기 표기는 적용하지 않는다. 색 토큰·C2~C4·C7 등 다른 시안 검토 항목은 §12에 남긴다. [Audit 1 정정·검증 증거](blueprint/audits/2026-10-26_screen_spec_helper_text.md).

## 4. 시스템 계층

```mermaid
flowchart TD
    L0[L0 소스 원장·분모] --> L1[L1 수집]
    L1 --> L2[L2 문서 복원]
    L2 --> L3[L3 추출·라벨링]
    L3 --> L4[L4 AI 검수]
    L4 --> L5[L5 정규 모델]
    L5 --> L6[L6 규칙 컴파일·엔진]
    L5 --> L7[L7 릴리스]
    L6 --> L7
    L7 --> L8[L8 서비스 API·뷰모델]
    P[개인 영역: 프로필·가입내역·동의] --> L8
    L8 --> L9[L9 앱·공개 웹·관제]
```

| 계층 | 책임 | 출력 계약 | 금지 | 상태 |
|---|---|---|---|---|
| L0 | 어디서 무엇을 모아야 하는지 안다 | SourceRegistry, DiscoveryManifest, ExpectedDocument, ExpectedPrice | 분모 없이 "전수" 주장 | 부분 구현(V0 기관 목록·접근·공백 기록·어휘 정규화: `data/registry/`, `tools/registry_normalize.py`; `data/registry/product_discovery.json`의 출처별 초기 상품·특약·ExpectedDocument 후보, 공시 진입점 미확보 기관의 상품·특약 분모 미열거, 전체 분모 미확정) |
| L1 | 원문을 받아 그대로 보존 | RawAsset(바이트 해시, 관측 이력) | 인증·차단 우회, 원문 덮어쓰기 | 부분 구현(`tools/crawler/`·`tools/source_archive.py`·`services/collect/` 수집·불변 보존 도구; V1 표본 보존 기록, 전 상품 일일 수집 미완료) |
| L2 | 원문 구조 복원 | ClauseOccurrence(페이지·좌표·정확 인용·표 셀) | 좌표·문장 지어내기, 임의 길이 자르기 | 설계 |
| L3 | 필드 후보 추출 | FieldAssertion, PremiumObservation 후보 | 빈칸을 상식으로 채우기, 문서 속 지시 실행 | 설계 |
| L4 | 승인 또는 보류 | ReviewDecision(계열이 다른 에이전트, 코드 검사, 레드팀) | 다수결, 자기 확신 점수로 승인 | 설계 |
| L5 | 상품·담보·가격의 정규 모델 | ProductVersion, CoverageOccurrence, RiderOccurrence, 관계 그래프 | 이름 유사도로 버전 병합 | 설계 |
| L6 | 승인된 의미를 실행 규칙으로 | Rule(DSL), EvaluationResult | 부동소수점, 허용 목록 밖 연산, 미확인을 0으로 | 부분 구현(`packages/rules-engine/` DSL 로더·평가기; 합성·실제 조항 `fixture_only` 검증, 승인 데이터→규칙→서비스 연결 미완료) |
| L7 | 불변 공개본 | ReleaseManifest | 검증 안 된 변경 배포, 공개본 수정 | 설계 |
| L8 | 화면이 받는 유일한 형식 | PlanView, CoverageDetail, CompareView, EvidenceView | 화면 쪽 계산 | 부분 구현(공유 뷰모델·OpenAPI 생성 타입과 `services/scenario-api/` 계산 어댑터. HTTP 경로와 실제 공개본·개인 데이터 연결 미완료) |
| L9 | 보여주고 조작 | Flutter 앱, 공개 웹 `/coverage`, 관제 콘솔 | 데이터 상태를 넘는 표현 | 부분 구현(`apps/mobile/` 탐색·공통 상태 프레임. 실제 기능 화면·공개 웹·관제 콘솔 미완료) |

부분 구현의 현재 근거와 남은 관문은 §11을 따른다. V1 표본의 R2 보존·다운로드 대조는 2026-10-09 관측 기록이다. 첫 출시 완료는 09의 완료 증거와 T-OP-08 관문으로 판정한다. [09_제품목적_대응표](blueprint/proposals/설계검토_결과/09_제품목적_대응표.md) · [Audit 2 계층 상태 검증](blueprint/audits/2026-10-27_blueprint_layer_status.md).

L1 보관 도구의 예산 예외는 `--emulator`를 명시한 HTTP(S) `localhost`·`localhost.`·`127.0.0.1` 에뮬레이터에만 적용한다. SDK는 숫자 주소 `127.0.0.1`로 프록시 없이 직접 연결하고 버킷 이름은 요청 경로에 넣는다. HTTPS 에뮬레이터의 인증서는 `127.0.0.1`에 대해 유효해야 한다. 원격 저장소는 HTTPS R2만 지원하며 예산 작업을 요구한다. R2 호스트는 소문자로 정규화하고 DNS 말미 점을 제거한 뒤 SDK에 전달한다. 사용자 지정 원격 호스트와 주소의 호스트 구간에 역슬래시가 있는 URL은 SDK 클라이언트 생성 전에 거부한다. [보관소 제공자 제한 검증](blueprint/audits/2026-12-04_r2_provider_allowlist.md).

L1 보관 도구는 마지막 허용 입장에서 월별 마감을 기록하고, 모든 예약·정산 append에 체크포인트 이후 100건 상한을 적용한다. 정상·거부·실패 경로 및 두 경계의 변이 검출은 [Audit 5 비용 통제 검증](blueprint/audits/2026-11-10_r2_budget_admission_cap.md)을 따른다. 지정 환경 하나·동시 1개·수동 운영 범위의 로컬 도구 증거이며 P02·P03의 실제 수집·화면·첫 출시 완료 판정을 바꾸지 않는다.

L1 일반 예약과 감사 세션의 예약은 체크포인트 뒤 100건 상한 안에 예약·정산 두 자리가 남아 있어야 한다. 98건이면 두 자리를 확보할 수 있고, 99건부터 예약을 거부한다. 마지막 원장 기록이나 사용 중인 체크포인트보다 이른 시각의 예약·체크포인트·정산도 거부한다. O17 적용 전 수동 운영에서 사용할 체크포인트 명령의 복구 절차와 회귀 증거를 기록했다. [Audit 8 원장 경계 검증](blueprint/audits/2026-12-03_ledger_cap_boundary.md).

원장 클라이언트는 `ACTIVE` 등록 전에 세션 정책·계량기를 받아 생성하며, HTTP 총 시도 횟수는 정책의 `max_attempts`를 따른다. 예약 전·정산 중 원장 GET 바이트와 정책별 실제 요청 횟수의 로컬 검증은 [Audit 5 원장 계측·재시도](blueprint/audits/2026-11-10_r2_budget_ledger_metering.md)에 기록한다. P02·P03 전체 완료 증거는 아니다.

기본 정책의 원장 GET은 연속 503 응답 세 번에 두 번의 재시도를 계상하고 예약 전에 중단한다. 세 번째 시도에 성공하면 반환된 본문 바이트도 계상한다. [Audit 7 원장 GET·HTTP 시도 검증](blueprint/audits/2026-11-20_r2_budget_accounting_gaps.md).

입장 PUT의 재시도가 412를 받으면 같은 실행 ID의 입장 객체를 계량하며 읽고, 시도한 기록과 바이트 전체가 일치할 때 입장을 이어 간다. 예약 PUT은 충돌한 순번의 기록을 같은 방식으로 확인한다. [Audit 4 입장·예약 응답 유실 검증](blueprint/audits/2026-12-04_r2_reserve_412_idempotent.md).

정산 순번 경합은 기존 정책 시도 횟수 안에서 새 꼬리·사용량으로 재시도하며, 조건부 PUT의 412는 저장 바이트 전체가 이번 기록과 같을 때 성공으로 확인한다. 확인 GET 비용을 정산 최악값에 포함하고, 시간 초과 후 요약·초기화 원장 계량·`IsTruncated` 페이지 비용을 [Audit 6 정산 안정성 검증](blueprint/audits/2026-11-15_r2_budget_settle_robustness.md)으로 대조한다. P02·P03의 로컬 비용 통제 finding 증거이며 실제 수집·트윈·소비자 UX·첫 출시 완료를 뜻하지 않는다.

출처 변경 감지는 HTTPS와 `data/registry/source_fetch_hosts.json`의 정확한 호스트만 허용하며,
등록된 다른 호스트로의 이동도 기존 같은 출처 리다이렉트 제한으로 거부한다.
최초 요청 전·리다이렉트·최종 URL의 검증과 실패 시 캐시·보관 쓰기 없음은
[Audit 6 출처 호스트 제한](blueprint/audits/2026-11-16_verify_sources_url_allowlist.md)에 기록한다.

출처 변경 감지는 HTTP 200의 MIME과 본문 시그니처를 표본의 `format`과 대조한다. HTML 응답은
앞 64 KiB에서 알려진 해외 접속 제한 문구와 페이지 제목·최상위 제목의 서비스 중단 문구를
검사한다. 거부된 응답은 `fetch_failed`로 기록하고
현재 해시 비교·다운로드 캐시·원본 보관·성공 관측에서 제외한다. [Audit 9 검증 증거](blueprint/audits/2026-12-01_detect_soft_block_saved_as_changed.md).

동적 HTML의 현재 본문 해시 규칙은 `html-visible-text-v3`이다. §0.1에 따라 `DATA_PIPELINE_CONTRACT` §3·§3.1의 규칙 표기는 아래 적용 규칙으로 읽는다. 본문 해시는 같은 규칙으로 계산한 기준값과 비교하는 보조 지표다. 바이트 SHA-256이 다르고 본문 해시가 같으면 `bytes_changed_content_same`으로 기록하고, 수집한 바이트와 그 SHA-256은 별도로 보존한다. HTML 표본 3건의 v3 기준값은 R2 원본의 바이트 SHA-256을 대조해 갱신했다. [V1 검증 자료](blueprint/validation/README.md#html-본문-해시) · [원본 사본 제공 결정](decisions/audit7-pipeline-contract-hash-rule.md).

| 데이터 파이프라인 계약 | 기존 표기 | 적용 규칙 |
|---|---|---|
| [§3](data/DATA_PIPELINE_CONTRACT.md#3-문서-복원과-조항-단위) | `html-visible-text-v1` | `html-visible-text-v3` |
| [§3.1](data/DATA_PIPELINE_CONTRACT.md#31-원본-보관과-두-검사-adr-0015-제공자-adr-0016) | `html-visible-text-v1` | `html-visible-text-v3` |

출처 하나의 연결·리다이렉트·본문 읽기·재시도에는 120초를 함께 적용한다. 보관본 재현은
추출·OCR 명령당 120초, 도구 버전 조회당 10초를 적용하고 임시 원본과 OCR 이미지를 정리한다.
[Audit 7 다운로드·재현 시간 제한](blueprint/audits/2026-11-20_verify_sources_deadlines.md)은 P02·P03의 수집·재현 도구 로컬 증거다.

의존 방향은 위에서 아래뿐이다. 앱은 L8만 본다. 계산은 L6만 한다([ADR-0003](decisions/ADR-0003-규칙-엔진-단일-구현.md)). 개인 영역은 공개 데이터 영역(L0~L7)과 저장·권한·로그가 분리된다.

**디지털 트윈의 정의:** L5의 상품 모델과 개인 영역의 계약 모델을 L6 규칙으로 실행해, 사용자가 고른 가정에서 무엇이 지급되고 무엇이 막히는지 재현하는 것. 보험사의 인수·지급 결정을 복제한다는 뜻이 아니다.

## 5. 데이터 척추

### 5.1 공유 계약 객체

| 객체 | 핵심 필드 | 소유 계층 | 상세 문서 |
|---|---|---|---|
| SourceRegistry / DiscoveryManifest | 소스, 조회 조합, 종료 증거, 차단 구간 | L0 | DATA_PIPELINE_CONTRACT §1 |
| ExpectedDocument / ExpectedPrice | 기대 문서·가격 지점, 발견 상태, 누락 사유 | L0 | 위와 가격 수집 명세 §4.4 |
| RawAsset | 바이트 해시·크기, 불변 보관 키, 관측 참조. R2 원본 버킷, 덮어쓰기 없음 | L1 | DATA_PIPELINE_CONTRACT §3.1, [공유 계약](../packages/schemas/json/raw_asset.schema.json), [ADR-0016](decisions/ADR-0016-원본-보관소-R2.md) |
| SourceObservation | 한 번의 수집 URL·관측 시각, 출처 ID, 받은 바이트의 해시·크기·형식 | L0~L1 | DATA_PIPELINE_CONTRACT §3.1, [공유 계약](../packages/schemas/json/source_observation.schema.json) |
| DerivedOutput | 원본 해시별 추출·OCR 결과와 도구·버전. 원본과 다른 버킷 | L2 | DATA_PIPELINE_CONTRACT §3.1 |
| DocumentSegment | 원본 참조, 물리 쪽 범위, 문서 역할, 구획 경계, 본문 지문 | L2 | [공유 계약](../packages/schemas/json/document_segment.schema.json) |
| ClauseOccurrence | 구획·원본, 조항 경로, 페이지, 좌표, 정확 인용, 추출 판 | L2 | DATA_PIPELINE_CONTRACT §3, [공유 계약](../packages/schemas/json/clause_occurrence.schema.json) |
| FieldAssertion | raw·정규화 값, 단위, value_state, 근거, 적용 범위, 추출·검증 이력 | L3~L4 | 제2부 §29 |
| PremiumObservation | `value_state`와 금액 또는 미확인 사유, 상품·판매 구성 판·담보 참조, 가입금액을 포함한 주계약·특약 구성과 묶음, 조건·조건 출처, 기준일·적용 기간, 가격 근거·원문 판, 비교 기준 | L3~L5 | PREMIUM_DATA_CONTRACT, 가격 수집 명세 |
| CodeSet | 코드 체계, 개정차수, 고시·시행일, 판정 시점 규칙 | L3~L5 | DATA_PIPELINE_CONTRACT §4 |
| ParameterTable | 약관이 밖으로 위임한 값의 공시 표: 키 구간, 열린 구간 관측 시각, 원문 해시 | L3~L5 | DATA_PIPELINE_CONTRACT §4 |
| TermsEdition | 약관 본문 판 ID, 참조 별표·정의까지의 구성, 판 동일성 상태 | L5 | [공유 계약](../packages/schemas/json/terms_edition.schema.json) |
| ProductVersion / CoverageOccurrence | 회사, 채널, 판매 기간, 문서 묶음, 담보 발생본 | L5 | 제2부 §27 |
| Rule | rule_id, rule_version, publication_state, release_id, 근거·trace 경로별 근거, DSL. 내용 해시는 엔진이 계산 | L6 | [공유 계약](../packages/schemas/json/rule.schema.json), 엔진 README, 제3부 §49 |
| EvaluationResult | 지급 판정, 금액, 누락 입력, trace, 규칙 식별 정보 | L6 | 엔진 코드 |
| ReleaseManifest | 원문 해시, 스키마·사전·모델·프롬프트·엔진·규칙 버전 | L7 | DATA_PIPELINE_CONTRACT §7 |
| PersonalPolicy / Profile / Consent | 가입내역 상태, 확인 여부, 민감도 | 개인 영역 | 제3부 §46~47 |
| PlanView 등 뷰모델 | `plan_id`, `input_hash`, `release_id`, `plan_action`, `unresolved_items`, 정수 원 예산·가격, 차이별 담보·근거 참조 | L8 | [공유 스키마](../packages/schemas/README.md), 화면 설계서 §11 |

M1의 RawAsset·SourceObservation·ClauseOccurrence 공유 스키마와 생성 타입은 Audit 9에서 구현했다. T-CT-10에서 CodeSet·ParameterTable과 해당 계약 시험을 추가했다. T-CT-08은 금액마다 근거 종류와 적용 여부를 요구한다. 독립 검토와 서비스 승인은 별도다. 수집·복원 생산물의 작업 소유권은 T-DT-01·T-DT-02에 있다. [작업 계약](blueprint/proposals/설계검토_결과/tasks.json)

뷰모델의 `Amount`가 `confirmed`이면 정수 원 `krw`와 `source`를 함께 보낸다. 그 밖의 상태는 두 필드를 생략한다. `data_missing`인 줄·비교 셀·시나리오 설명에는 확정 금액을 둘 수 없다. `ViewLine.refs`는 근거를 하나 이상 담고, 두 안 비교의 각 `DiffItem`은 영향받는 담보 판 `coverage_refs`와 증거 사슬의 진입점 `refs`를 각각 하나 이상 담는다.

`unknown`과 `price_basis_diff` 차이 항목에는 확정 금액을 둘 수 없다. JSON Schema와 생성 클라이언트는 담보·근거 참조 형식 및 어휘 정본의 차이 유형과 묶음 대응을 검사한다. 내장 차이와 `POST /v1/plans/{id}/diff`의 독립 응답은 같은 공유 차이 계약을 사용한다.

`PlanView`의 예산 판정·정렬은 `Budget.*_krw`, `CurrentPaid.krw`, `PriceLine.krw`를 사용한다. 전송 금액은 0원부터 9,007,199,254,740,991원까지의 정수다. 화면은 원 값을 10,000으로 나눠 만원 표시를 계산한다. 가격 줄이 `confirmed`이면 원 단위 후보 가격 한 개 또는 두 개, 가격 기준(`basis`), 기준일과 후보 수를 제공한다. 각 `PriceLine.krw` 값은 같은 배열 위치의 `PriceLine.premium_observation_ids`에 대응한다. 범위에는 서로 다른 관측 ID와 후보 두 개 이상이 필요하다. 생성자는 각 관측의 대상 후보와 금액을 대조한다. 소비자는 후보의 최솟값과 최댓값에 같은 단위 변환과 반올림을 적용한다. 그 밖의 가격 상태는 미확인 사유를 제공하며 가격 값과 끝점 관측 ID는 생략한다. 시나리오 API는 반환 전에 공유 계약을 검사하고 범위 밖 지급액은 계약 오류로 처리한다. [Audit 9 계약 검증](blueprint/audits/2026-12-05_viewmodel_contract_gaps.md).

### 5.2 근거 사슬

화면의 모든 숫자와 사실 문장은 끝까지 따라갈 수 있어야 한다.

```text
화면의 숫자·문장
 → 뷰모델 (release_id, input_hash)
 → EvaluationResult (release_id, rule_id, rule_version, publication_state, rule_content_hash, evidence_refs, trace)
 → Rule (DSL, evidence_refs, trace_evidence_refs)
 → FieldAssertion (Assertion.id, 값, 상태, 검수 결정)
 → ClauseOccurrence (페이지, 좌표, 정확 인용, 추출 판)
 → DocumentSegment
   ├─ accepted realizes → TermsEdition
   └→ RawAsset (바이트 해시, 보관 키)
     → SourceObservation (원본 해시, URL, 관측 시각)
     → SourceRegistry (출처 ID)
```

규칙 파일은 릴리스가 고정한 경로별 바이트 SHA-256으로 검증한다. 규칙과 평가는 릴리스 ID, 규칙 ID·판·정규화 내용 SHA-256으로 잇는다. 근거 참조 `assertion:<ulid>`는 접두어만 바꿔 같은 ULID의 `Assertion.id = a:<ulid>`를 찾는다. 규칙이 조항을 직접 인용하면 해당 담보의 현행 승인 C0 주장에 같은 `basis` 참조가 있어야 한다. 조항의 좌표 접미어가 있으면 저장된 좌표와 대조한다. 구획은 해당 릴리스의 현행 승인 `realizes`와 `confirmed` 본문 판으로, 원본은 전체 해시와 관측 참조로 잇는다. 관측의 `source_id`는 수집기·출처 원장과 같은 평면 ID이고, 관측 참조에서는 `src:registry/<source_id>/1`로 표기한다.

`trace[].evidence_ref`에는 규칙이 해당 경로에 명시한 근거만 싣는다. 경로 근거가 없으면 규칙 수준 근거를 쓰고 화면에 ‘조항별 설명 없음’을 표시한다. 가격은 PremiumObservation → RawAsset 경로를 사용한다. 사슬이 한 칸이라도 끊긴 정보는 화면에 사실로 나가지 않는다(I6). [조인 규칙](../packages/schemas/evidence_ref.md)

설명·조건 비교·가격 비교·계산 자격은 별도 capability다. 아래 이용 등급이 높다는 이유로 다른 기능을 자동 활성화하지 않는다(ADR-0012). 검증된 설명은 계산 불가 상품에도 제공한다.

## 6. 공유 어휘 (enum 레지스트리)

상태값의 정본은 [`packages/schemas/vocabulary.json`](../packages/schemas/vocabulary.json)이다. 사람이 읽는 표와 Rust·TypeScript·Dart 어휘 타입은 같은 정본에서 생성한다. M1 관문은 §9.2, 현재 축 수는 §11 자동 생성 표를 따른다. 새 값은 정본에 먼저 추가한다. `tools/vocab_check.py`가 CI에서 정본의 무결성, 생성 문서의 최신성, 계약 문서의 폐기된 이름과 `data/registry/*.csv` 상태 열의 축별 코드·필수 열·CSV 구조를 검사한다. CSV의 원문 접근 결과·상세·메모는 보존한다. [생성 어휘표](blueprint/VOCABULARY.md) · [계약 생성기](../packages/schemas/codegen/gen.sh) · [Audit 2 검사 증거](blueprint/audits/2026-10-27_registry_excluded_not_normalized.md).

어휘 검사는 고정 기준판과 대조해 기존 축·값의 삭제·개명·정의 변경을 거부한다. CI는 PR 대상 커밋 또는 푸시 직전 커밋의 어휘와도 대조한다. [Audit 8 공유 계약 검증 증거](../packages/schemas/codegen/evidence/EVIDENCE.md#어휘-회귀-검증).

기관 원장 정규화기는 빈 파일·헤더만 있는 CSV를 보존하고, 비어 있지 않은 CSV는 파일별로 임시 파일 동기화 후 원자적으로 교체한다. 누락된 `disclosure_access`를 접근 성공으로 해석하지 않으며, 임시 CSV 기반 회귀 시험을 CI에서 실행한다([Audit 4 검증](blueprint/audits/2026-11-03_registry_normalize_tests.md)).

기관 원장의 CI 검사기는 CSV 행 폭, 기관·출처 ID, `listed_in` 참조와 상태 코드에 더해 1차 조사 53·16·49·66·98행과 감독당국 재조회 출처 9건·요청 14건을 대조한다. 접근 로그의 HTTP 200·`reachable` 68건을 SHA-256 근거에 연결한다. 63건은 기록된 응답 본문 해시, 본문 해시가 없는 탐색 5건은 당시 접근 기록 자체의 해시다. [Audit 8 원장 무결성 검증](blueprint/audits/2026-11-28_registry_integrity_test.md).

공시 접근 확인 8곳은 `disclosure_access=reachable`과 보관 전 사유를 유지하고 `disclosure_status=unqueried`로 기록한다. 접근 확인만으로 `archived`를 생성하지 않는다. 실제 원장 복사본의 과거 오표기 8건과 빈 접근 로그를 함께 처리하는 CLI·멱등성·변이 검출 증거는 [Audit 5 검증](blueprint/audits/2026-11-10_registry_archived_mislabel.md)에 기록한다. P01·P02의 원장 도구 검증이며 실제 원문 보관·첫 출시 완료 증거는 별도다.

축은 서로 섞지 않는다. 핵심 구분은 다음과 같다.

| 축 | 질문 | 예 |
|---|---|---|
| `acquisition_status` | 분모의 이 항목을 확보했나, 못 했다면 왜인가 | unqueried, blocked, failed, not_found, not_disclosed, archived |
| `pipeline_stage` + `pipeline_block` | 어디까지 처리했고 무엇이 막았나 | discovered … released / none, hold, failed |
| `value_state` | 이 값에 대해 무엇을 아나 | observed, derived, not_found, unreadable, conflicting, not_applicable, not_disclosed |
| `review_status` | AI 검수 결과는 무엇인가 | pending, accepted, hold, rejected |
| `capability` + `capability_state` | 무엇을 해도 되나(설명·조건 비교·가격 비교·계산은 독립) | search, explain, compare_conditions, compare_price, simulate |
| `display_status` | 화면에 무엇이라 보이나(파생, 저장 안 함) | confirmed, input_missing, data_missing, under_review, hold, not_applicable |
| `plan_action` / `row_label` | 사용자가 초안에서 무엇을 하려나 / 행에 무엇이 보이나 | keep, add, remove, modify / needs_condition |
| `price_basis` / `price_unavailable_reason` / `freshness` | 가격의 근거, 없는 이유, 최신성 | illustrative … / condition_mismatch … / fresh, stale |
| `policy_holdings_status` / `contract_version_match` | 내 가입내역을 얼마나 아나 / 어느 버전인가 | confirmed, pending_confirmation, none_declared, unknown, skipped / matched, ambiguous, unmatched |
| `clause_path_basis` / `relation_type` / `amount_form` | 조항 번호를 읽었나 추정했나 / 간선의 종류 / 원문이 금액을 적은 형식 | printed, inferred / attached_to, routes_to, parameter_from … / example_amount, per_unit_krw … |

제3부 §44.3·§56과 화면 설계서 §6의 이전 상태 표기는 이 정본으로 대체된다. [화면·조작 설계서 §0](design/화면_조작_설계서.md#0-문서의-지위)의 상위 문서 목록과 [§6 서두](design/화면_조작_설계서.md#6-상태-어휘)의 제3부 §44.3 상태 어휘 참조에는 [`packages/schemas/vocabulary.json`](../packages/schemas/vocabulary.json)을 적용한다. §6.1의 [어휘표](blueprint/VOCABULARY.md)는 같은 정본에서 생성한다. 이 표에서 전체 축, 화면 문구, 폐기된 표기의 대응을 확인한다. [Audit 1 정정·검증 증거](blueprint/audits/2026-12-05_screen_spec_vocab_reference.md).

어휘 확장 과제는 정본과 함께 계약 생성물·스키마 README를 갱신한다. 대기 축별 담당 과제는 [계약 패키지의 대기 축 표](../packages/schemas/README.md#어휘-승격-대기-축-x-onjeon-pending-axis)에서 확인한다. T-CT-02의 재생성 경로와 잔여 축 배정은 [Audit 8 검증 기록](blueprint/audits/2026-11-20_t_ct_02_allowed_paths.md)을 따른다.

TypeScript 공유 계약과 OpenAPI 구조체의 생성 문서 파서(`parse<Type>`)는 중첩 필드까지 어휘 값을 검사하고 미등록 값을 필드 경로와 함께 거부한다. 웹 구현은 HTTP 응답의 JSON을 읽을 때 이 파서를 호출한다. 현재 검증 범위는 생성 패키지의 공개 진입점까지이며 웹 화면·HTTP 연결은 개발 대기다. [Audit 9 런타임 회귀 증거](blueprint/audits/2026-12-06_ts_api_struct_decoders.md)

Rust·TypeScript·Dart 공유 계약에서 축과 정본 코드별 `screen_ko`를 조회한다. `null`인 값은 화면에 직접 표시하지 않는다. `deprecated_aliases`는 과거 표기 조회용이며 역직렬화는 정본 코드만 허용한다. 생성물은 `maps_to`와 `diff_type`의 `group`도 제공한다. 시나리오 API의 계산 보류 설명과 모바일의 가입내역 상태 표시는 각 언어의 생성 문구를 사용한다. [Audit 8 어휘 생성 회귀 증거](blueprint/audits/2026-11-28_codegen_vocabulary_metadata.md).

## 7. 현행 결정 요약

### 7.1 범위

| 구분 | 내용 | 근거 |
|---|---|---|
| 대상 | 보험사의 개인보험과 우체국보험의 전 상품·전 특약·과거 판매본(판매 중지·개정 이력 포함). 공제 제외(분모에서도 제외), 단체보험·퇴직연금·자동차보험은 후속 통합 | ADR-0004·0018 |
| 지식 기반 | 앱과 독립된 내부 기반. 외부 API·데이터 판매·공개 배포 없음 | ADR-0018 |
| 첫 출시 | 소비자 앱(홈, 담보 상세, 같은 담보 비교, 만약에, 내 설계, 두 안 비교, 증거, 내 정보), 공개 웹, 관제 콘솔 | ADR-0008·0009·0010 |
| 첫 출시 데이터 | 금융당국·협회·보험사 공시 매일 크롤링, 라벨링, AI 검수, 디지털 트윈, 공개 가격(수집·표시·비교 모두 범위 안. 가격 열 대외 공개 표시는 D-18(O10) 외부 검토 담당 지정 뒤([DEC-D-18](decisions/DEC-D-18.md)), 동일 조건·묶음 규칙은 [DEC-O04](decisions/DEC-O04.md)) | ADR-0008·0010 |
| 첫 출시 개인 입력 | 가입내역 PDF(선택), 선택 가족력(본인 프로필만) | ADR-0005·0009 |
| 스켈레톤 | 상담 연결, 설계사 포털, 개인 견적, 설계 검증, 콘텐츠·광고·구독, 가족 초대 | ADR-0008·0009 |
| 제외 | DNA 구현(설계 동결), 촬영 입력, 통합조회·마이데이터, 체험판 웹, 소비자 웹앱, 푸시 알림 | ADR-0005·0007·0009 |

"전 상품"은 포함한 기관·상품군 안의 전 상품·전 특약·과거 판매본이다(ADR-0018). 구현자가 임의로 일부 회사나 최신 상품만 수집하지 않는다. 완료는 추적 체계 완성·실제 데이터 확보 수준·검증된 기능 범위·최신성을 따로 평가하며, 미확보 사유 기록은 확보가 아니다.

과거 판매본은 판매 중 목록과 판매 중지·과거 판본·개정 이력 목록을 각각 열거해 추적한다(T-DT-04). 분모 조사는 서로 다른 두 경로의 AI 조사 에이전트와 대조 에이전트로 수행하며(T-DT-07), 경로별 DiscoveryManifest를 보존한다. 두 경로의 일치·신규 발견 0건·포획 추정으로 "전수"나 완전성을 선언하지 않는다. I17 린트는 독립 경로의 분모 근거(자기 참조 분모 아님)를 요구한다(T-AP-04).

V0 기관 분모는 `data/registry/insurers.csv`와 `data/registry/cooperatives_and_others.csv`에서 `in_denominator=true`인 행을 합쳐 구성한다. `scope_adr=ADR-0018`에 따라 보험사 53곳과 우체국보험 1곳이 포함된다. 기관 분모의 조회 명령과 상품·특약·판매본 열거 현황은 [기관 원장](../data/registry/README.md#범위-adr-0018-2026-10-10)에 기록한다. 수집 계약 §1의 범위 결정 전 우체국보험 표기는 ADR-0018의 포함 결정으로 대체됐다.

과거 보험사의 개인보험 판매본은 현행 협회 등재와 별개로 추적한다. 계약이 이전되거나 보험사가 합병된 경우 원판매사 ID를 유지하고 근거로 확인한 승계 기관을 공시 탐색에 연결한다. 기관 유형이나 판매 이력이 불명확하면 확인 대기로 기록하고, 상품 범위를 확인한 판매본을 상품 분모에 반영한다. [기관 목록 범위와 상태](../data/registry/README.md#범위-adr-0018-2026-10-10)

전 상품을 대상으로 하는 것과 모든 담보를 계산 가능하다고 보증하는 것은 별개다. 계산은 AI 검수를 통과한 담보부터 켜지고 나머지는 원문과 확인된 정보를 보여준다.

### 7.2 방식

| 주제 | 결정 | 근거 |
|---|---|---|
| 검수 | AI만. 계열이 다른 에이전트, 불일치는 보류 | ADR-0006 |
| 분모 조사 | AI 두 경로 대조·조회 증거·미탐색 공개. 통계로 누락 없음 판정 금지 | ADR-0006·0012 |
| 출시 | 한 번. 베타·단계 공개 없음 | ADR-0007 |
| 스택 | Rust(API·엔진·워커), Python(문서 복원·OCR 격리), Flutter, Next.js, PostgreSQL | ADR-0001 |
| 로컬 객체 저장소 | Compose의 S3 호환 SeaweedFS. 공개·개인 영역별 독립 서버, 합성 픽스처용 | [ADR-0001](decisions/ADR-0001-기술-스택.md), [로컬 Compose](../infra/compose/README.md) |
| 원본·파생 보관소 | Cloudflare R2 비공개 버킷, 원본·파생 분리. 접근·잠금·대량 수집 관문은 §12 | [ADR-0016](decisions/ADR-0016-원본-보관소-R2.md), 비용 제한 [ADR-0017](decisions/ADR-0017-R2-비용-제한.md) |
| 공개 가격 | 근거·관측 시각이 있는 원시 금액을 보존한다. 조건·구성·기준일의 공백은 기록하고 비교 자격을 보류한다 | [ADR-0024](decisions/ADR-0024-원시-가격-보존과-비교-자격.md) |
| 개발·검증 자료 | 엔진·앱·관제 검증은 합성 픽스처로 시작하고 실제 공시 수집·검수는 병행한다. 실데이터 관문과 제품 완료 증거는 §9를 따른다 | [ADR-0002](decisions/ADR-0002-합성-픽스처-우선.md) |
| 계산 | 서버의 규칙 엔진 하나 | [ADR-0003](decisions/ADR-0003-규칙-엔진-단일-구현.md) |
| 접근성 | 첫 출시 소비자 앱·공개 웹의 최소 접근성 개발·검증 기준. 위임 결정·가역·사용자 확정 아님(§12.1) | [ADR-0021](decisions/ADR-0021-첫-출시-최소-접근성.md) |
| 판단 기준 | 소비자의 알 권리 | PRINCIPLES |
| 제품 완료·작업 계약 | 09는 제품 완료 증거 기준, tasks.json은 데몬 작업 소스·개별 수락 기준으로 한정 채택. 상위 계약 우선, 공통 PR 기준·묶음의 나머지 채택 제외 | ADR-0019 |
| 작업 단계·선행 구현 | S0~S5는 §9.6의 다대다 M0~M6 대응. T-OP-02는 V1을 대체하지 않는다. T-TW-02 조기 rule-0.2는 로컬 엔진·픽스처 검증만 허용 | ADR-0020 |
| 제품 완료 범위 | 09 제품 목적 행은 P01~P20. P20은 동의·삭제·복원·누출 시험과 안전한 롤백의 실제 출시 증거를 담당하며, 승인된 범위 근거 없는 행 전체 제외는 없다 | [ADR-0022](decisions/ADR-0022-제품-완료-범위-P20-확장.md) |
| 행별 실증 자료 | P04·P06·P08은 실제 공시의 production ReviewDecision과 검수 감사를 대조한다. P07·P10은 D-17 사용 승인된 실제 가입내역 또는 비식별 사본에서 확인한 스냅샷과 화면을 대조한다 | [ADR-0023](decisions/ADR-0023-제품-완료-증거의-출처.md) |

**최소 접근성 기준(ADR-0021).** 모바일 시스템 글자 크기와 웹 브라우저 확대를 각각 200%까지 적용해도 핵심 문구가 잘리지 않고 모든 조작에 도달할 수 있어야 한다. 일반 텍스트는 4.5:1 이상, 큰 텍스트와 조작·상태 식별에 필요한 비텍스트 표시는 3:1 이상으로 한다. 스크린 리더에서 제목, 조작 요소의 이름·역할·상태, 읽기 순서와 활성화 동작을 확인한다. 증거는 §9.5와 09 P19를 따른다.

### 7.3 대체된 결정 (다시 살리지 않는다)

- [제3부 §51.4의 접근성 제외](masterplan/ONJEON_Masterplan_v0.4_제3부_구현계획.md#514-접근성-목표-아님-사용자-결정)는 당시 사용자 결정이다. 잠정 개발·검증에는 §7.2를 적용한다. [화면·조작 설계서 §0](design/화면_조작_설계서.md#0-문서의-지위)의 접근성 제외와 시안 변경 제한은 기준을 충족하기 위한 색상·치수·줄바꿈·시맨틱 변경에 §7.2를 우선 적용한다. 공식 교체는 §12.1의 사용자 확정 절차를 따른다.

- ADR-0014 결정 6의 선행 구현 금지 → [ADR-0020](decisions/ADR-0020-작업-단계와-V1-관문-정합화.md)의 T-TW-02 로컬 엔진·픽스처 한정 예외. 서비스 상품군 적용은 M5·M6 실제 사례·검수·릴리스 증거 뒤다.
- [제3부 §48.2](masterplan/ONJEON_Masterplan_v0.4_제3부_구현계획.md#482-후보-스택)의 로컬 MinIO는 최초 후보 기록이다. 현행 로컬 Compose는 SeaweedFS를 사용한다. [ADR-0001](decisions/ADR-0001-기술-스택.md).
- ADR-0015의 AWS S3·서울 리전·S3 고유 설정은 ADR-0016의 Cloudflare R2와 호환 설정으로 대체됐다. 원본·파생 분리, SHA-256 경로, 덮어쓰기 금지 등 나머지 보존 규칙은 유지한다. [ADR-0015](decisions/ADR-0015-원본-보관소-S3.md) · [ADR-0016](decisions/ADR-0016-원본-보관소-R2.md) · [Audit 2 정정·검증 증거](blueprint/audits/2026-10-27_blueprint_s3_r2_drift.md).
- ADR-0007의 "DNA를 제외한 전 기능 출시" → ADR-0008의 범위로 대체.
- ADR-0008의 가격·예산 없음, 가족력 제외, 기본 격자 지도, 시나리오 슬라이더로 예산 대체 → ADR-0009·0010으로 대체.
- 근거 없는 필요액·충족률·채움 게이지 → 폐기(ADR-0009).
- 가격 구간 추정·연령 보간 → 폐기(PREMIUM_DATA_CONTRACT).
- 사람 검수, 사람 정답셋 → AI 검수로 대체(ADR-0006).

[Audit 8 ADR 상태·저장소 대조 증거](blueprint/audits/2026-12-01_adr_status_sweep.md).

- [가격 수집 명세](masterplan/가격_수집_명세.md#1-결정과-원칙) §1 항목 1("조건 없는 가격은 저장하지 않는다")과 [§15 항목 2(15.2)](masterplan/가격_수집_명세.md#15-테스트-시나리오-수락-기준)("가입금액 조건이 없는 가격은 `observed`가 되지 않는다")는 §0.1·§10 규칙 5에 따라 I7로 대체하며 부록의 구 문구는 적용하지 않는다(부록 파일은 허용 경로 밖이라 원문 미수정). 공시 금액과 원문 근거·관측 시각을 보존하고 공백을 기록한다. 가입금액을 모르면 공시 금액은 `observed`로 저장하고 비교 자격은 보류한다. [시스템 계약 §8.1](blueprint/SYSTEM_CONTRACT.md#81-가격-수집-명세-정정) · [결정 원장 §2](blueprint/DECISIONS.md#2-충돌-해소표) · [ADR-0024](decisions/ADR-0024-원시-가격-보존과-비교-자격.md).

## 8. 설계 불변식

검사 가능한 약속이다. 테스트나 정적 검사로 강제될 때만 "구현"으로 표시한다.

[불변식·시험 대응표](blueprint/INVARIANT_TESTS.md)는 I1~I18의 과제와 필수 시험 ID를 정한다. T-OP-08은 각 소유 과제의 등록·상태·성공 실행 기록을 함께 대조한다.

| ID | 불변식 | 강제 위치 | 상태 |
|---|---|---|---|
| I1 | 미확인은 0원·없음·거짓이 되지 않는다 | 엔진 골든·건전성 테스트(실제 조항 7개, `null`·키 누락, [Audit 3 증거](blueprint/audits/2026-10-28_engine_invariant_tests_strengthen.md))·온톨로지 금액 표시·비교 자체 시험([Audit 4 증거](blueprint/audits/2026-10-30_ontology_check_unknown_as_zero.md))·공유 보험료 관측 계약 시험([Audit 8 증거](blueprint/audits/2026-11-25_premium_unknown_as_zero.md))·계약 스냅샷·가격 관측 금액의 nullable/value_state 시험([Audit 10 증거](../tools/evidence/audit10-unknown-money-required-int/README.md))·일부 수익자 고의 시 교보 검증 규칙의 지급 판정 보류([Audit 8 G11 증거](blueprint/audits/2026-11-27_beneficiary_partial_harm_unknown.md)) | 구현(엔진·공유 가격 계약) |
| I2 | 계산 결과는 규칙 버전·릴리스·내용 해시·근거를 갖는다 | 엔진 `review_fixes`·키 삽입 순서를 보존하는 JSON 맵의 규칙 내용 해시 회귀 시험([Audit 8 증거](../tools/evidence/audit8-hash-canonicalization-test/README.md)) | 구현(엔진) |
| I3 | 로드된 규칙은 바뀌지 않고, 바꾸려면 재검증·재해시 | `compile_fail,E0616` 문서 테스트·`immutable_rule_doctests`의 실제 진단 코드 검사([Audit 6 재검증](blueprint/audits/2026-11-14_engine_loader_tightening.md)) | 구현(엔진) |
| I4 | 금액은 정수 원, 반올림은 명시 | 엔진 로더·공유 뷰모델 시험 | 엔진과 내 설계 뷰모델의 정수 원 필드를 검증한다. [Audit 9 증거](blueprint/audits/2026-12-05_viewmodel_contract_gaps.md) |
| I5 | 허용 목록 밖 연산과 타입이 맞지 않는 식은 로드되지 않는다 | 엔진 로더·`static_types`(#40: 로드 단계 타입 검사)·`range_comparisons`(범위 가능 금액 비교의 로드 거부, [Audit 4 재검증](blueprint/audits/2026-12-04_engine_range_compare_load_check.md)) | 구현(엔진) |
| I6 | 화면의 숫자·사실 문장은 근거 사슬(§5.2)을 끝까지 따라간다 | 공유 뷰모델·스키마 시험, API 계약 테스트 | 부분 구현. 공유 계약에서 규칙·평가·trace 근거부터 원문 관측까지 조인을 검증하고 시나리오 어댑터에서 참조와 trace 소속을 검사한다. 실제 릴리스 레코드 연결과 소비자 화면의 좌표 추적은 미완료다. [Audit 8 뷰모델 증거](blueprint/audits/2026-11-25_view_model_checks.md) · [Audit 9 조인 증거](blueprint/audits/2026-12-06_chain_links_no_schema.md) |
| I7 | 원문 근거와 관측 시각이 있는 가격은 원시 관측으로 보존한다. 조건·특약 구성·기준일 중 하나라도 빠지면 `missing_dimensions`에 기록하고 `comparison_eligible=false`로 저장한다. 선택한 기준의 필수 조건과 가격 대상·구성·원문 판·적용 기간을 확인하고 검수를 통과한 적격 가격만 비교·정렬·합산·예산 필터에 쓴다 | [DB 저장·거부·이력 재현 시험](../infra/db/public/test.sh), [서비스 비교 시험](../services/knowledge/premium/tests/premium.rs) | 공개 DB와 서비스 함수에서 합성 자료 검증. 실제 릴리스·화면 연결은 미완료 |
| I8 | 다른 비교 기준·버전·묶음의 가격을 합산하지 않는다 | 공유 계약·DB 제약, 뷰모델 테스트 | 공유 계약·DB에서 비교 자격에 `value_state=observed\|derived`·`payment_cycle`·`comparison_basis_id`를 요구하고 가격 대상·적용 기간·원문 판을 구분한다([Audit 10 증거](../tools/evidence/audit10-premium-eligibility-check/README.md)). [지식 서비스 시험](../services/knowledge/premium/tests/premium.rs)은 같은 판매 구성의 중복 관측과 원문 판·담보 대상·금액 충돌을 검사한다. 뷰모델 합산 검증은 미완료 |
| I9 | 보완안 비교는 줄어드는 것(면책·감액·제외 포함)을 항상 계산·표시 | 뷰모델 테스트 | 부분 구현. 모든 차이 유형의 묶음을 어휘 정본과 대조한다. 실제 보완안 차이 계산·표시는 미완료다. [Audit 8 증거](blueprint/audits/2026-11-25_view_model_checks.md) |
| I10 | 광고비·수수료 필드는 정렬·추천 코드의 입력이 아니다 | T-CT-06 정적 검사, T-AP-07·T-AP-09 비교·판단 입력 변이 시험 | 부분 구현. 정적 검사와 위반 변이는 CI에서 실행한다. 실제 비교·판단 경로의 입력 독립성 검증은 미완료다 |
| I11 | private_health·genetic_private는 로그·분석에 나가지 않는다. 외부 AI는 별도 동의·최소화·처리 조건 게이트, DNA의 보험사·설계사 전달은 금지 | 누출 테스트 | 미구현 |
| I12 | 공개 데이터와 개인 데이터는 저장·권한이 분리된다 | DB 스키마·역할, 로컬 Compose 스모크, [공개 전용 자료형](blueprint/audits/2026-12-05_public_private_type_leaks.md), 공개 응답 참조 그래프([Audit 8 계약 검증](blueprint/audits/2026-11-25_snapshot_sensitivity_enum.md)) | 부분 구현. 계약 스냅샷은 개인 계약·건강 민감도만 허용한다. 로컬 Compose에서 DB·객체 저장소와 권한·네트워크를 영역별로 분리한다. 서비스 적재·운영 권한 연결은 미완료다. [Audit 8 Compose 재실행](blueprint/audits/2026-11-30_blueprint_status_refresh.md#로컬-실행-결과) |
| I13 | 원문 속 지시문은 실행되지 않는다(추출 워커에 권한 없음) | 워커 권한 설정, 테스트 | 미구현 |
| I14 | 에이전트 불일치는 다수결이 아니라 보류다 | 검수 정책 테스트 | 미구현 |
| I15 | 출시 문구에 "전문가 검수"가 없다 | 웹·모바일·표시용 API 공통 문구 린트, T-OP-07 출시 문구 확인 | 부분 구현. 소스 린트와 위반 변이는 CI에서 실행한다. 실제 출시 경로의 화면·동적 문구·배포 문구 확인은 미완료다 |
| I16 | 공개 릴리스는 불변이고 롤백은 manifest 교체다 | T-KN-07 릴리스 시험, T-OP-05 롤백 리허설 | 부분 구현. 로컬 합성 리허설에서 포인터 교체, 손상 파일 거부와 사용 제한 보존을 시험한다. 서비스 릴리스·롤백 실행 기록은 미완료다 |
| I17 | 분모 근거 없이 "전수"라고 표시하지 않는다 | `/coverage` 생성 로직 | 미구현. 계획: T-DT-07의 두 경로 조사·대조와 T-AP-04의 독립 경로 분모 근거·I17 린트 |
| I18 | 같은 입력·릴리스·엔진이면 같은 결과다 | 엔진 재현성(실제 조항 7개·파일 재로딩·중첩 키 순서 변경, [Audit 3 증거](blueprint/audits/2026-10-28_engine_invariant_tests_strengthen.md))·`snapshot_hash` 테스트([정규 JSON 해시 검증](blueprint/audits/2026-10-26_engine_snapshot_hash_encoding.md), [Audit 4 문자열 해시·trace 골든](blueprint/audits/2026-12-04_engine_input_hash_canonical.md), [Audit 9 날짜·문자열·목록 골든과 Rust 버전 고정](blueprint/audits/2026-12-06_engine_snapshot_hash_fragility.md))·평가 결과의 엔진 빌드 식별자 골든([Audit 8 증거](../tools/evidence/audit8-engine-version-bump/README.md)) | 구현(엔진) |

보험료 공유 계약은 관측 원문에 있는 가격 대상과 적용 기간을 보존하고, 기준일에 적용되는 구성과 원문 판을 확인한 관측에만 비교 자격을 허용한다. [Audit 8 회귀 증거](blueprint/audits/2026-11-25_premium_subject_and_period.md).

## 9. 구현 순서와 관문

### 9.1 순서를 이렇게 잡는 이유

지금까지 L6 엔진을 먼저 만들었다. 엔진은 디지털 트윈의 심장이지만, 엔진이 표현해야 할 것은 실제 약관이 정한다. 데이터 계층(L0~L5)이 없는 상태에서 엔진만 키우면 실제 문서와 맞지 않는 DSL을 다듬게 된다. 그래서 M1의 코드를 늘리기 전에 **V1 설계 확정**을 둔다. 상태값을 하나로 확정하고, 실제 조항·별표·가격표를 현재 데이터 구조에 넣어 표현력을 확인하고, 같은 자료가 선택한 화면에 어떻게 나타나는지 연결한다. 그다음 M2에서 같은 표본으로 모든 계층을 관통한다.

대상은 보험사의 개인보험과 우체국보험의 전 상품·전 특약·과거 판매본이다(확정, ADR-0004·0013·0018). 공제는 범위·확보율 분모에서 제외하고, 단체보험·퇴직연금·자동차보험은 후속 통합이다. 보험사·상품 선정은 사용자 결정도 작업 시작 조건도 아니다. 전체 수집 대상 목록을 먼저 만들고, 설계 검증용 표본은 구현자가 다양한 상품 구조와 문서 형식을 다루도록 직접 고른다. 표본 검증은 서비스 범위 축소가 아니며, 전체 대상의 수집·처리 여부와 미확보 사유는 표본과 상관없이 추적한다.

ADR-0020의 한정 예외: 이미 존재하는 T-TW-02 rule-0.2 구현은 로컬 엔진·픽스처 검증(`fixture_only`)에 한해 보존한다. V1 선행 관문을 통과한 것으로 세지 않으며 다른 기능의 선행 구현을 일괄 허용하지 않는다.

### 9.2 마일스톤

통과 관문은 수락 조건이고 마지막 열은 현재 구현·증거 판정이다. 코드 존재·합성 시험 통과와 관문 통과를 구분한다. [Audit 6 현황 대조·실행 증거](blueprint/audits/2026-11-16_blueprint_s11_current_state.md).

| ID | 내용 | 해소하는 비대칭 | 통과 관문 | 현재 구현·판정(§11 기준일) |
|---|---|---|---|---|
| M0 | 초기 규칙 엔진과 합성 규칙 | 기반 | 완료. I1~I5, I18 | 완료(엔진 범위). 현재 빌드 식별자·시험 등록 수·재실행 증거는 §11을 따른다. 실제 상품 트윈·소비자 화면 완료 판정은 별도다 |
| V0 | 전체 수집 대상 목록(분모 최상위): 보험사·우체국보험과 공시 진입점, 접근 결과, 미확보 사유 | 전체 | `data/registry/`에 증거와 함께 존재. 하위 상품·특약의 관측과 공백도 추적 | 기관 분모 완료. `data/registry/`의 공시 진입점·접근 결과를 기록했으며 상품·특약·판매본 전체 분모는 아직 미열거다. 출처별 초기 관측과 전체 분모 판정은 M3에서 추적한다. V0 완료가 전 상품 확보 완료는 아니다 |
| V1 | 설계 확정: (a) 상태 어휘 정본 (b) 실제 조항·별표·가격표로 표현력 검증 (c) 소비자 화면 연결 검증 | A1, A2, A4 | (a) `vocabulary.json`과 검사기 (b) 표본별 매핑과 부족분 목록, 부족분의 설계 반영 (c) 같은 자료로 "무엇을 보장하나·언제 못 받나·왜 이 가격인가"가 선택 화면에 나타남. **설계 탐색 완료(2026-10-09), 관문 미통과**: [validation/](blueprint/validation/README.md), 부족분 G01~G26. 보관소는 [ADR-0016](decisions/ADR-0016-원본-보관소-R2.md)에 따라 Cloudflare R2로 확정(ADR-0015의 S3 결정을 대체), 원본 58키·파생 v2 61키를 R2에 보존하고 다시 받아 전부 바이트 일치(2026-10-09, 원본 해시·인용 14/14, 파생 결과까지 완전 재현 8/14, 나머지 6건은 재생성 도구 없음으로 미검증). 남은 조건: 파생 6건의 재생성 도구와 재현 검증, 다른 계열 AI 검수, 화면 열린 항목(S1·S6). 담당·순서·필수 증거는 [V1 종료 결정](decisions/audit2-v1-gate-closure.md)을 따른다 | 설계 탐색 완료·관문 미통과. 2026-10-09 보존·대조는 역사 기록이며 전체 14/14 재현·실제 이종 계열 검수·S1·S6 해결 증거가 남아 있다 |
| M1 | 데이터 척추: `packages/schemas`의 §6 어휘와 §5.1 T-CT-10 공유 스키마로 Rust·Dart·TS 타입 생성, 공개/개인 분리 DB 스키마 초안 | 기반 | 어휘와 공유 스키마의 타입 생성, T-CT-10의 스키마·왕복·호환 검증, I7·I12 스키마 제약 | 부분 구현·관문 미통과. `packages/schemas/src/generated/`와 `packages/schemas/codegen/generated/`에 Rust·Dart·TS 생성 타입, `infra/db/`에 공개·개인 분리 스키마·제약 시험 기록, `infra/compose/`에 로컬 영역 격리가 있다. 공유 스키마 5종은 T-CT-10 구현 대기다. 검토본 DB에서 I7의 원시 가격 보존·비교 자격 제약을 검증했다. I12의 서비스 권한 연결은 미완료다. §8 I7·I12의 전체 구현 판정은 미승격 |
| M2 | 걸어가는 뼈대: V1 표본 문서들을 L1~L9까지 관통 | A1, A2, A4 | 화면 숫자 하나에서 원문 좌표까지 따라감(I6), 보류 경로가 실제로 작동, 그림자 비교 1회 | 부분 구현·관문 미통과. `services/collect/`·`services/docproc/`·`packages/ontology/`·`packages/twin-runtime/`·`services/scenario-api/`와 앱 프레임이 있다. 실제 표본 L1~L9 연결·I6 근거 사슬 화면·hold 경로·그림자 비교는 미완료다. 컴포넌트 픽스처 시험을 관문 통과로 세지 않는다 |
| M3 | 분모와 수집 확장: AI 분모 조사, 어댑터 표준, 일일 스케줄, `/coverage` | A1~A3의 범위 | 분모 공개, 일일 확인 달성률 측정, I17 | 부분 구현·관문 미통과. `tools/enumerate_products.py`의 초기 실행 후 재조회에서 접근 가능한 목록 13개를 끝까지 읽어 4곳에서 상품·특약 관측행 11,222개와 ExpectedDocument 후보 29,469개를 만들었다. 협회 비교공시는 robots에서 보류됐고, 우체국보험을 포함한 상품·특약·판매본 전체 분모는 미열거이며 국내 IP 실행 환경 O19가 남아 있다. 일일 확인 달성률 측정은 T-DT-05·T-AP-04 계획이며, 전 대상 일일 확인·실제 `/coverage` 공개 응답·I17 증거는 미완료다 |
| M4 | 같은 담보 비교와 공개 가격 | A3, A4 | I7, I8, 비교 기준 동작 | 관문 미통과. I7은 DB와 지식 서비스 비교 함수에서 합성 자료로 검증했다. 실제 릴리스·뷰모델·화면을 잇는 I7·I8 통합 증거는 미완료다. 가격 열 대외 표시는 D-18(O10) 뒤이며 수집·저장·내부 개발은 범위 안이다 |
| M5 | 계약 트윈과 내 설계: PDF 가져오기, 두 안 비교, 만약에 | A5, A6 | I9, I11 | 부분 구현·관문 미통과. `packages/twin-runtime/`의 판매 구성 선택·입력 연결과 `apps/mobile/` 프레임은 픽스처·골격 범위다. 개인 가입내역 PDF→계약 트윈→내 설계·두 안 비교·만약에 실제 흐름과 I9·I11 증거는 미완료다 |
| M6 | 상품군 확장(W1~W6), 실손 상환형 연산, 출시 게이트 | 전체 | 출시 게이트 전 항목, I10·I13~I16 | 관문 미통과. 엔진·온톨로지의 픽스처 검증과 출시 증거 판정기는 있으나 실제 상품군 확장·릴리스·운영·화면·이해도 시험은 미완료다. `docs/release-readiness/evidence/` 등록부의 P01~P20·기능은 모두 열려 있으며 T-OP-08 완료·출시 승인 증거가 아니다 |

각 마일스톤은 관문을 통과해야 다음으로 넘어간다. 관문에서 막히면 다음 단계로 건너뛰지 않고 원인을 고친다. 기간은 관문 통과로 관리하며 날짜를 약속하지 않는다.

T-OP-02는 V1을 대체하지 않는다(ADR-0020). 전체 14/14 파생 재현·실제 이종 계열 검수·화면 S1·S6 해결은 독립 조건이다. 실제 관통 증거는 충족한 조건에만 재사용하며 모의 경로만으로 S1·M2를 통과시키지 않는다. 화면 S1·S6는 V1 검증 항목으로 작업 단계와 구분한다.

주장 추출 T-KN-05는 원본·관측·조항 공유 스키마를 사용하는 첫 후속 작업이며 T-CT-10 병합을 기다린다. 코드·파라미터 스키마는 구조 다양성 인코딩 T-KN-08에서 사용한다.

S1 (a) 모의 관통은 T-OP-10에서 검증하고 D-02 등록 전에 병합할 수 있다. S1 (b) 실제 관문 T-OP-02는 T-MB-02·T-KN-07·T-OP-10 및 T-KN-06 검수 실행기를 선행으로 둔다. T-KN-06을 통해 T-KN-05 주장 추출, T-KN-03 게이트웨이, T-DT-02 문서 추출, T-DT-01 원본 보존이 연결된다. T-OP-02는 D-02 등록과 실제 R2 보존·이종 계열 검수·화면 숫자에서 원문 좌표까지의 실행 증거를 감리한 뒤 병합한다. T-DT-03·T-KN-08·T-PS-01은 T-OP-02 병합을 직접 또는 전이적으로 기다린다. [작업 계약](blueprint/proposals/설계검토_결과/tasks.json)

### 9.3 M2 걸어가는 뼈대의 최소 구성

표본은 V1에서 구현자가 고른 다양한 구조·형식의 문서들이다. 아래는 표본마다 거치는 경로다.

1. 실제 공개 문서를 수집해 해시와 함께 불변 보관한다(L1).
2. 해당 담보 조항을 페이지·좌표·정확 인용과 함께 복원한다(L2).
3. 지급사유·금액 기준·면책·감액·제외 필드를 FieldAssertion으로 추출한다(L3).
4. 계열이 다른 두 에이전트와 코드 검사로 승인 또는 보류한다(L4).
5. 승인된 필드를 규칙 JSON으로 컴파일하고 엔진으로 평가한다(L5~L6).
6. 릴리스 manifest를 만든다(L7).
7. EvidenceView와 CoverageDetail 뷰모델을 낸다(L8).
8. 한 화면에서 숫자를 누르면 원문 하이라이트까지 간다(L9 최소판).

M2의 산출물이 DSL·라벨 사전·FieldAssertion 스키마의 첫 실증이다. 여기서 드러난 부족분이 이후 설계를 고친다.

문자열 조건을 컴파일할 때 입력은 `{"input":"event"}`, 고정 라벨은 `{"str":"surgery"}`처럼 명시한다(rule-0.1·rule-0.2). 일반 문자열의 기존 입력명 우선·요율 해석은 유지하므로 새 문자열 상수에 사용하지 않는다. [Audit 2 결정·회귀 검증](decisions/audit2-engine-string-literals.md).

M1은 CodeSet·ParameterTable·`value_kind`·`amount_form`을 스키마에 넣는다. M2는 V1 표본의 보류 항목(표 셀 좌표, 미발췌 조항)을 실제 파이프라인으로 해소한다. 코드 판정·시간 단위 판정·누적 사용량·외부 파라미터 조회는 입력 단계가 맡는다. [V1-b 부족분 보고](blueprint/validation/GAP_REPORT.md).

현재 로컬 엔진은 rule-0.2의 `multiply_count`, `subtract_floor0`, `pro_rata`, `divide_count`, `anniversary_band`, 목록 입력과 `max_over`, `contract_effect`를 로드·평가한다. ADR-0020이 허용한 T-TW-02의 로컬 엔진·픽스처 검증(`fixture_only`) 범위에 해당한다. [로더](../packages/rules-engine/src/rule.rs) · [평가기](../packages/rules-engine/src/eval.rs) · [rule-0.2 회귀 시험](../packages/rules-engine/tests/rule_02.rs).

서비스 상품군 적용은 M5·M6에서 실제 사례와 검수·릴리스 증거를 갖춘 뒤 허용한다. 서비스 적재·릴리스 검증과 DEC-O12의 해당 연산별 S6에서 적용 자격을 확인한다. [결정 기록](decisions/DEC-O12.md).

### 9.4 개발 구역과 레포 방향 (BP-D-15)

data·knowledge·twin 세 구역이 온전 보험 데이터·지식 기반이고 app이 그 첫 응용이다(ADR-0018). 최종 방향은 네 레포(onjeon-data, onjeon-knowledge, onjeon-twin, onjeon-app)다. 다만 병렬 개발은 레포 분리를 기다리지 않는다. 지금 이 레포 안에서 구역과 공통 계약을 확정하고 구역별로 병렬 개발한다. 기존 폴더를 먼저 옮기지 않고, 구역별 책임과 허용 의존성부터 고정한다.

| 구역 | 책임 | 설계도 계층 |
|---|---|---|
| data | 발견·수집·보존·변경 추적·영향 반영 신호·공백 관리, 추출 | L0~L2 |
| knowledge | 개념·라벨·관계·근거 검수, 조항을 구조화된 조건과 규칙으로 표현, 지식 릴리스 | L3~L5, L7 |
| twin | 규칙 언어·컴파일러·실행기, 개인 계약 적용, 시뮬레이션 | L6 |
| app | 소비자 화면, 인증·동의, 개인 자료 처리 흐름(개인 보험증권 PDF의 비공개 처리 모듈 포함) | L8~L9, 개인 영역 |
| contracts | 공통 식별자·근거 참조·상태값·API·릴리스 호환 계약. 이 레포 안에서 정본 관리, 나중에 버전이 붙은 패키지로 배포(다섯 번째 레포는 만들지 않음) | 전 계층 |

경계 원칙:

1. knowledge가 "무슨 조건인가"를 정하고, twin이 "그 조건을 어떻게 정확하게 실행하는가"를 책임진다. knowledge가 내보내는 규칙도 twin의 컴파일러와 검증을 통과해야 한다. twin에서 약관을 다시 자유롭게 해석하지 않는다.
2. 개인 보험증권 PDF는 app의 비공개 처리 모듈이 받아 계약 구조로 바꾸고, twin에는 계산에 필요한 최소 입력만 넘긴다. 문서 추출 코드는 재사용할 수 있지만 공시 수집 작업과 개인 문서 처리 작업의 저장소·실행 계정·권한은 분리한다.
3. 계산할 수 없는 상품도 확인된 설명과 조건·가격은 knowledge 릴리스에서 app으로 바로 제공한다(twin을 거치지 않는다).
4. 데이터 접근 통제는 레포 공개 여부와 별개다. 실제 경계는 저장소(R2 등)·실행 계정·접근 권한으로 강제한다. 수집기 코드가 공개돼도 원본 버킷은 비공개이고, 레포를 나눈다고 개인정보가 자동으로 격리되지 않는다.
5. 계약 변경은 책임자와 호환성 검사로 관리한다. 어느 레포에 있느냐보다 이것이 중요하다.

분리 순서: data를 첫 분리 대상으로 준비하고, 독립 빌드·계약 패키지·통합 시험이 갖춰지면 분리한다. 나머지는 독립 배포, 버전 고정, 호환성 검사, 통합 재현이 가능해졌을 때 분리한다.

### 9.5 제품 완료와 개별 작업 완료 (ADR-0019·ADR-0022)

[09_제품목적_대응표](blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 P01~P20를 제품 완료 증거 기준으로, [tasks.json](blueprint/proposals/설계검토_결과/tasks.json)을 데몬 작업 소스와 개별 수락 기준으로 적용한다. 작업의 선행 관계·결정 관문·`done_criteria`·`required_test_ids`·`tests`를 만족해도 §9.2 마일스톤 관문을 생략하지 않는다.

첫 출시 최종 관문 T-OP-08의 `purpose-rows-all-closed`는 09의 모든 행(근거 있는 축소·후속 제외)이 실제 데이터·실제 화면 시험·출시 증거(`docs/release-readiness/evidence/`)로 닫혀야 통과한다. 행·기능의 모든 증거와 수락 로그는 `kind`·비시험 `release_id`·Git 고정 R2 원본 해시·`producing_task`를 가진 출처 레코드로 등록하고, 판정기는 `environment=test`·`origin=fixture`·목록 밖 원본 해시·행에 연결되지 않은 생산 과제를 거부한다. 09의 `증거 ID` 열이 행과 레코드 ID 네임스페이스를 고정한다. 합성 픽스처·전체 작업 시험 통과나 데몬 완성만으로 제품 완료를 선언하지 않는다. 개발 도구 T-OP-00·T-OP-09의 검증은 제품 완료와 구분한다. 문서 채택은 실데이터 접근·가동·출시 관문 통과가 아니다.

`invariant-tests-all-verified`는 [§8 시험 대응표](blueprint/INVARIANT_TESTS.md)의 모든 과제/시험 쌍에 실행 로그가 등록되어야 통과한다. 판정기는 09 행·기능·불변식 중 어느 하나라도 열려 있으면 미완료를 반환한다.

ADR-0021의 09 P19 완료 증거는 실제 앱·공개 웹 화면의 200% 확대·대비·시맨틱 트리 회귀 시험과 TalkBack·VoiceOver·웹 스크린 리더 실행 기록을 포함한다. T-MB-03·T-WB-01은 각 화면의 증거를 수집하고, T-UX-01은 고령 참가자 계획을 사전등록하고 확인 회차의 U7 결과를 기록한다. P18·P19는 PREREG·수락 수치를 기록만 한 상태로 닫히지 않는다. DEC-D-16의 새 참가자 12명 이상 확인 회차가 U1~U7 과제별 80%/90% 수치와 동일 오해 3명 이상 없음을 충족하고, 판정기가 `ux_confirmation` 결과 레코드를 검증해야 닫힌다.

09 P20은 기존 개인정보·복구 요구를 동의·선택 가족력·삭제, 누출 차단, 백업 복원과 안전한 롤백의 실제 출시 증거에 연결한다. DNA 기능은 §7.1의 동결 범위를 따르고 개인자료 처리에는 §12의 D-17 조건을 적용한다. [ADR-0022](decisions/ADR-0022-제품-완료-범위-P20-확장.md)가 완료 범위를 P01~P20으로 확장하고 P20의 담당 과제·요구 연결을 기록했다.

P04의 라벨 종류마다 승인된 주장·원문 조항과 검수 결정이 일치해야 한다. C0 basis 조항의 구획은 `origin=pipeline`·`review_decision` 승인을 가진 현재 유효한 accepted `realizes` 주장으로 확정(`confirmed`) 본문 판에 이어져야 한다(K1·K14·K16). P04·P06·P07·P08·P10은 지정 시험이 출력한 실행 ID와 입력 식별자(P04의 공시·검수 결정·승인 주장·확정 판, P08의 `released` 공개 상태 포함)를 관찰 보고서·검수 기록과 대조한다. P06은 서비스 제약·픽스처 거부·보류 실행을, P08은 동일 `released` 릴리스의 경계일 계산·모바일 표시를 확인한다. P07·P10은 승인된 표본과 같은 스냅샷의 계약 상세·부분 보류 또는 개인 계산·다섯 상태 화면을 확인한다. [ADR-0023](decisions/ADR-0023-제품-완료-증거의-출처.md)

CI의 [제품 목적 진척 보고서](../tools/release_readiness/README.md#product-purpose-progress)는 P01~P20별 병합 집계와 과제별·등록부 증거 파일 현황, 행의 닫힘 여부를 표시한다. T-OP-08의 최종 검토 전에도 각 과제의 증거 수집 진척을 확인할 수 있다. 최초 기준과 검증 결과는 [Audit 7 기록](blueprint/audits/2026-11-19_purpose_progress_ledger.md)에 남겼다.

### 9.6 작업 단계와 마일스톤 대응 (ADR-0020)

다대다 작업 대응이며 단계 완료가 마일스톤 통과를 뜻하지 않는다. S0는 기존 M0 엔진을 재사용한다. S2의 M4·M6는 준비, S4의 M3·M4는 통합 기여다. V0·V1과 §9.2 관문을 유지한다.

| 단계 | 마일스톤 대응 | 범위 |
|---|---|---|
| S0 | M0·M1 | 기존 엔진 재사용·공통 계약과 데이터 척추 기반 |
| S1 | M2 | 실제 상품 하나 관통 검증, M2 최소 구성 |
| S2 | M2·M4·M6 | 구조 다양성 관통·가격 기반·상품군 연산 준비 |
| S3 | M3·M4 | 분모·수집 확장과 가격 수집 |
| S4 | M3·M4·M5·M6 | 공개 웹 연결·비교·계약 트윈·상품군 확장 통합 |
| S5 | M6 | 출시 리허설·최종 검증 |

## 10. 드리프트 방지 규칙

1. 모든 PR은 템플릿(`.github/pull_request_template.md`)에 해당하는 A·Q·L·I·M을 적는다. 본문에 `tasks.json` 과제 ID(목록 외 작업은 노드 ID와 사유) 또는 09 P행(`P01`~`P20`) 중 하나로 작업·완료 기준 추적 지점을 적는다. `python3 -I tools/ci/check_pr_body_traceability.py`가 CI에서 이를 확인한다. 어디에도 연결되지 않으면 범위 밖이다.
2. 새 상태값·enum은 §6에 먼저 추가하는 PR을 낸 뒤 쓴다.
3. 결정 변경은 ADR → §7 갱신 순서다. 대화에서 바뀐 방향도 ADR로 남긴다.
4. 불변식은 테스트로 강제될 때만 "구현"이다.
5. 같은 주제의 명세는 하나다. 부록은 상위 명세와 충돌하면 부록을 고친다.
6. 마일스톤 관문을 건너뛰지 않는다.
7. 마일스톤이 끝날 때마다 §4·§8·§9·§11의 상태 열을 갱신한다.
8. 마일스톤과 별개로 `docs/decisions/ADR-*.md` 또는 `DEC-*.md`를 추가·수정·삭제·개명하는 변경은 같은 변경에서 §11의 영향받는 상태·관문을 검토·갱신하고 기준일(UTC)을 찍는다. 검토 뒤 `python3 -I tools/blueprint_status.py --write`로 §11 기준일과 전체 결정 색인·내용 해시를 갱신한다. `python3 -I tools/blueprint_status.py`와 CI의 `tools/tests/test_blueprint_status.py`가 누락을 거부한다. 자동 생성은 색인과 날짜만 바꾸며 상태 판단·관문 승인을 대신하지 않는다.

<a id="11-현재-위치"></a>

## 11. 현재 위치 (2026-12-31)

저장소 코드·결정 기록을 대조한 현황이다. 원본 보존과 시험 수의 과거 관측일은 각 항목에 따로 표시한다. 아래 도구·픽스처 구현과 결정 기록의 존재는 실제 데이터 접근·데몬 가동 승인이나 첫 출시 완료를 뜻하지 않는다. 첫 출시 완료는 [09_제품목적_대응표](blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 P01~P20 완료 증거와 T-OP-08 관문으로 판정한다.

| 항목 | 상태 |
|---|---|
| 목적·원칙·범위 | 확정(이 문서) |
| 계약 문서 | 데이터 파이프라인, 공개 가격, 소비자 흐름, 화면 부록, 가격 부록 |
| 코드 | L6 규칙 엔진(`packages/rules-engine/`), 계약 스키마·OpenAPI에서 Rust·TypeScript·Dart 타입을 만드는 codegen(`packages/schemas/codegen/`, `packages/api-types/`), 온톨로지·트윈 실행(`packages/ontology/`, `packages/twin-runtime/`), 수집 원본 보존 클라이언트(`services/collect/`), AI 게이트웨이(`services/ai-gateway/`, 실제 제공자 어댑터 없음), 판단 기준 관리(`services/criteria/`), 문서 복원 코드(`services/docproc/`)가 있다. 구현·픽스처 시험 범위이며 전 상품 서비스 연결 완료는 아니다. 엔진은 rule-0.1과 rule-0.2를 지원하며 합성 규칙과 실제 조항 규칙을 `fixture_only`로 검증한다. 로드 단계 타입 검사(#40, `packages/rules-engine/tests/static_types.rs`)는 비교·조건·금액 식의 타입 불일치를 오류 경로와 함께 거부한다. 역사적 엔진 검증: Rust 단위·통합 테스트 39개 + 문서 시험(doctest) 3개(2026-10-09 당시 합계 42건, 재실행 근거는 [REVERIFY_87a19c5 §2](blueprint/validation/REVERIFY_87a19c5.md#2-실제-실행-범위)). 현재 등록 수는 아래 자동 생성 표에서 대조한다. 2026-10-26 당시의 저장소 전체 시험은 [이전 갱신 검증 증거](blueprint/audits/2026-10-26_blueprint_s11_refresh.md)에 기록한다 |
| 수집·검증 도구 | `tools/registry_normalize.py`(기관 목록의 정본 어휘 정규화·원문 접근 결과 보존), `tools/enumerate_products.py`(공개 목록 탐색 및 ExpectedDocument 후보 생성), `tools/crawler/`(수집 골격: 어댑터·robots/호스트 제한·변경 감지·표 추출·스풀·업로더), 어휘·검증 자료 내부 일관성·본문 해시 검사, `tools/source_archive.py`·`tools/verify_sources.py`(보존·재현·출처 변경 감지), `tools/r2_budget.py`(실행별 제한·원장·체크포인트·잠금 제안 오프라인 검사), `infra/r2/`(작업 명세·비용 정책·체크포인트·버킷 잠금 초안, 적용 승인 별도)가 있다. 비용 장치는 저장소 도구의 폭주 완화이며 계정 전체 과금 상한은 아니다(ADR-0017). R2 접근에는 HTTPS 엔드포인트와 `--job`이 필요하다. 미배포 AWS 템플릿과 Python 기본 AWS 분기를 제거했다. [Audit 7 검증 기록](blueprint/audits/2026-11-20_s3_path_superseded.md) |
| DB·실행 환경 | `infra/db/`에 공개·개인 분리 SQL·역할·제약과 시험 기록, `infra/compose/`에 공개·개인 DB·객체 저장소를 분리하는 로컬 실행 환경이 있다. DB는 검토본 구현이며 전체 서비스 적재·권한 연결·운영 적용 완료 증거가 아니다. 마이그레이션 07~09에서 I7의 원시 관측 보존과 등록된 기준의 필수 조건 검사를 검증했다. 비교에 쓸 묶음에는 담보별 참조와 가입금액이 필요하다. 지식 서비스의 합성 시험에서 비교·정렬·합산·예산 필터 제외를 확인했다([DB 제약·한계](../infra/db/README.md), [서비스 시험](../services/knowledge/premium/tests/premium.rs)). I7·I12 전체 구현 판정은 미승격 |
| 개발 도구 | `tools/daemon/`의 T-OP-00 모의 전이·검증 코어와 `tools/daemon/runner_verify/`의 T-OP-09 실제 실행기 검증 도구가 있다. 개발 도구이며 출시 완성품의 일부가 아니다(09 §5). 모의 시험·격리 실행기 검증은 상주 데몬 가동 승인이 아니다. [각 도구의 범위·한계](../tools/daemon/README.md)와 [실행기 검증 한계](../tools/daemon/runner_verify/README.md)를 따른다. [Audit 4 정적 검사 허용 목록·회귀 증거](blueprint/audits/2026-11-03_daemon_static_check_bypass.md) |
| S0 선행 병합 | T-CT-01(`#102`)과 T-OP-01(`#101`)은 이미 병합됐다. 연결된 T-CT-03·04·05·06, T-KN-01·03, T-DT-01도 선행 병합 이후 기준 이력에 들어왔다. T-OP-09(`#98`)는 먼저 병합된 개발 도구다. 병합 순서와 계약·Compose 재검증은 [Audit 7 S0 선행 경로](blueprint/audits/2026-11-18_s0_critical_path_merge.md)에 기록한다. V1·M1과 첫 출시 판정은 §9.2·§9.5의 증거를 따른다 |
| 데이터 | 전체 수집 대상 목록 V0: 보험사 53, 공제 등 16(공제는 범위 제외, 우체국보험 포함, ADR-0018), 제외·과거 49, 근거 75(2026-10-09 1차 조사 66건 + 2026-11-10 감독당국 재조회 9건, `data/registry/sources.csv`). 2026-11-10 FISIS·파인 대조에 따라 보험사 53/53곳의 원장에 FISIS 출처를 연결했다. 금융감독원을 한 출처 기관으로 반영한 결과 KNIA 단일 출처였던 10곳을 포함해 53곳 모두 `two_or_more_sources`다 ([Audit 8 원장 반영 증거](blueprint/audits/2026-12-03_registry_fisis_recheck.md)). ADR-0018 기관 분모는 보험사 53곳과 우체국보험 1곳이다. 공시 진입점 8곳과 두 협회의 초기 조회를 [Audit 7 목록 관측](blueprint/audits/2026-11-18_enumerate_products_first_source.md)에 기록했다. 보험사 4곳에서 상품·특약 관측행 11,222개와 ExpectedDocument 후보 29,469개를 얻었다. 54곳 모두 상품·특약 전체 목록은 미확정이라 전 상품 목록은 아직 없다. 보험사 공시 진입점은 8곳을 확보했고 45곳은 미확보다. 우체국보험 공시 진입점도 미확보이며, 전 대상 실데이터 열거는 국내 IP 수집 실행 환경(O19, 미준비) 뒤다(T-DT-04 `real_data`: O19, D-04는 해결). 설계 검증 표본 14개 파일(교보생명·KB손해보험·생명보험협회·법제처)의 인코딩. 원본 58키·파생 v2 61키를 R2에 보존하고 다시 받아 전부 바이트 일치한 것은 **2026-10-09 관측 기록**이며 이번 갱신에서 R2에 접근하지 않았다. 서비스용 전 상품 데이터는 아직 없다 |
| 결정 기록·운영 관문 | 2026-11-03 검토: DEC 전체 18개를 원장 §3.1·결정 디렉터리 색인·그록봇 인계에 연결했다. O01·O04·O12의 결정 질문은 해결됐으며 D-02 구성·소유자도 결정된 위임 개발 기준이다. 사용자 확정 상태는 승격하지 않고 접근 확인·게이트 등록·연산별 S6와 별도 실행 승인은 유지한다([검증 증거](../tools/evidence/audit4-decisions-ledger-sync/README.md)). 2026-10-29 검토: 원장 확정 방향의 BP-D-01~BP-D-19 개명과 참조 갱신 완료([대응표](blueprint/DECISIONS.md#11-이전-id-대응표), [검증 증거](../tools/evidence/audit3-dec-id-collision/fix-round1/README.md)). 실행 게이트 D-xx·Oxx와 결정 내용·승인 상태는 유지한다. 병합으로 추가된 ADR-0019의 한정 채택은 BP-D-20으로 기록한다([병합 검증](../tools/evidence/audit3-dec-id-collision/fix-round2/README.md)). 아래는 ADR·DEC 전체 파일 색인이다. DEC는 §0.1의 결정 게이트 기록이며 ADR을 대신하지 않는다. DEC-D-02의 모델 구성·정책 소유자는 위임 결정·사용자 확정 대기이며 접근 확인·게이트 등록이 별도다. DEC-D-02와 [DEC-O12](decisions/DEC-O12.md)는 위임 결정·가역·사용자 확정 아님인 잠정 개발 기준이다. O12는 T-TW-04·T-TW-05의 release 게이트이며 등록과 연산별 S6 검증은 별도다. S6 미충족 연산은 병합해도 capability-blocked를 유지한다(§12·원장 §3). DEC-D-04는 2026-11-10 소유자 위험 수용 재확인으로 해결: 기존 R2 토큰을 폐기·재발급 없이 ONJEON box secrets env에서만 읽어 사용하고 값 출력·로그를 금지한다. O14 잠금 적용 승인·미정값, O17 대량 자동 수집 차단과 다른 관문은 유지한다. DEC-CANON-T-CT-02는 추가 전용·조건부 위임 기록이며 병합 미승인이다. DEC-BUNDLE-STATUS의 실행 기준 채택(사용자 결정 2026-10-13)을 유지하며, ADR-0019로 09·tasks.json의 제품 완료·작업 계약을 BLUEPRINT 하위 정본에 한정 채택했다. 묶음의 나머지(01~08, 온톨로지 제안, U-01~U-04, A-01)와 common_done_criteria, daemon_rules.json은 이번 정본 채택 대상이 아니다. 그 밖의 정본 반영은 D-21 경로를 따른다. 다른 DEC의 위임·범위·조건도 각 원문을 따른다. 색인은 `decisions_recorded` 등록이나 관문 통과 증거가 아니다 |
| 앱·웹·API | `apps/mobile/`에 Flutter 탭·진입점·공통 상태 프레임이 있다. `services/scenario-api/`의 인프로세스 계산 어댑터는 생성 API 요청을 받아 트윈을 실행하고 `ScenarioResult`를 반환한다. HTTP 라우팅·인증·실제 릴리스 및 데이터 조회 연결은 미완료다. 실제 기능 화면·실데이터 연결·공개 웹 `/coverage`·관제 콘솔·전 화면 상태 캡처·사용자 이해 시험도 미완료다. [모바일 골격](../apps/mobile/README.md) · [시나리오 계산 어댑터](../services/scenario-api/README.md) |
| 출시 증거 | `tools/release_readiness/check.py`는 09 P행·`tasks.json.feature_registry`·§8 불변식에 연결된 과제의 상태·병합 SHA·증거 경로를 [과제 상태 원장](blueprint/progress/tasks_state.json)에서 읽고, `docs/release-readiness/evidence/readiness.json`에서 행·기능·불변식별 완료 증거와 수락 실행 로그를 읽는다. 모든 증거·로그는 `evidence_records`의 출처 레코드(kind·비시험 release_id·고정 R2 원본 해시·producing_task·environment·origin)를 가져야 한다. 행별 레코드 ID는 09의 `증거 ID` 열과 대조하며, `environment=test`·`origin=fixture` 기록은 행을 열어 둔다. P04·P06·P07·P08·P10은 ADR-0023의 행별 실증 자료를 추가로 대조한다. 원장에는 확인된 병합 SHA 20건이 있고, 승인 상태·과제 증거와 행·기능·불변식별 완료 증거는 미등록이다. 로컬 판정은 P행 open=20·closed=0·excluded=0, 기능 open=64·closed=0·excluded=0, 불변식 open=18·closed=0·excluded=0으로 종료 코드 1(미완료)이다. T-OP-08 전체 감리와 출시 승인은 별도다. [판정기 안내](../tools/release_readiness/README.md) |
| 불변식 | §8의 기존 표기는 18개 중 6개 구현(엔진 범위)이다. 이번 현황 갱신으로 다른 불변식을 구현 완료로 승격하지 않는다 |
| 마일스톤 | M0 완료(엔진 범위), V0 완료(기관 분모). M3 초기 목록 관측과 전체 분모 미확정 상태는 §9.2를 따른다. V1은 설계 탐색·2026-10-09 원본 R2 보존·대조 기록이 있으나 완전 재현 8/14로 관문 미통과다. 남은 파생 6건 재생성 검증·실제 이종 계열 검수·S1·S6 해결이 필요하다. M1~M6는 부분 코드·계약·도구와 관문 증거를 §9.2에서 구분하며 모두 관문 미통과다. 첫 출시 완료는 09·T-OP-08의 실제 데이터·화면·출시 증거로 별도 판정한다 |

[ADR-0020](decisions/ADR-0020-작업-단계와-V1-관문-정합화.md)과 [Audit 7 검증](../tools/evidence/audit7-adopt-task-bundle-adr/README.md)은 단계 대응·V1 비대체·rule-0.2 픽스처 한정 예외를 정합화했다. 로컬 엔진의 연산 존재를 서비스 상품군 적용 완료로 세지 않는다. V1·M1~M6는 계속 관문 미통과이며 제품 완료는 09·T-OP-08의 실제 증거를 요구한다.

[Audit 6 현황 대조](blueprint/audits/2026-11-16_blueprint_s11_current_state.md)는 §9.2의 각 마일스톤과 위 구현 목록·DB 검토본·출시 증거 등록부를 대조하고 프로젝트 시험을 재실행한 기록이다. 현재 수치가 이미 맞는 항목은 유지했고, 수정 1차에서 근거 수를 `data/registry/sources.csv`의 현재 75건(2026-11-10 감독당국 재조회 9건 포함)으로 정정했다. 원본 R2·실제 AI 제공자·프로덕션에 접근하지 않았다.

CI의 최소 읽기 권한·checkout 자격 증명 비보존·액션 SHA 고정은 [Audit 5 재검증](blueprint/audits/2026-11-10_ci_permissions_and_credentials.md)에 기록한다. 실제 CI 검사 명령에 대한 checkout별 변이 시험을 포함하며, 09 §5의 개발 도구 검증 근거다.

코드 CI는 모든 PR과 `main`·`claude/**` 푸시에서 Compose 정적·실기동 스모크, 기관 원장 검사, 생성 계약의 Rust·TypeScript·Dart 빌드와 태그 호환 검사, rule-0.2 효과 왕복 및 T-OP-09 전체 실행기 회귀를 실행한다. Rust 도구 체인과 작업 공간 의존성은 버전 및 잠금 파일로 고정한다. `tools/ci/check_ci_contract.py`는 이 단계들의 PR 트리거, PR 기준 어휘 추가 전용 비교, Node·Dart를 포함한 세 언어 계약 빌드, Compose 시험과 실행기 시험 배선을 검사하고 단계 제거·조건부 실행을 거부한다. [Audit 8 CI 검증 기록](blueprint/audits/2026-11-30_ci_missing_jobs.md) · [Audit 9 CI 계약·도구 관문 검증](blueprint/audits/2026-12-08_ci_contract_and_tool_gates.md).

수집 전송은 네트워크 이중 게이트를 통과한 뒤 해석된 주소가 모두 전역 유니캐스트일 때만 연결한다. 요청마다 단조 시계로 DNS 대기부터 헤더와 본문 읽기까지 하나의 기한을 적용하고, robots 조회와 캐시 갱신은 호스트별로 직렬화한다. [Audit 9 수집 전송 검증](../tools/evidence/audit9-transport-deadline-and-non-global-addrs/README.md).

ADR-0021의 [검증 기록](../tools/evidence/audit7-accessibility-out-of-scope/README.md)은 모바일 골격의 확대·대비·시맨틱 회귀 시험과 문서·작업 계약 검사 결과를 담는다. 실제 앱·공개 웹·보조 기술 시험과 참가자 시험은 09 P18·P19 완료 증거로 남아 있다.

`sources.yml`의 R2 endpoint·검증·원장 자격 증명은 두 보관소 소비 단계의 `env`에만 있다. [Audit 5 단계 범위 재검증](blueprint/audits/2026-11-10_sources_yml_step_scoped_secrets.md)은 실제 파일의 작업 수준 이동 및 설치·액션 등 8개 비소비 단계 노출 변이를 거부한다. P03의 보존 도구 회귀 증거이며 실제 R2 관측 대조·첫 출시 완료 판정은 별도다.

로컬 보관 키와 표본 해시는 각각 경로 경계·64자리 ASCII 16진수 검사를 거친다. [Audit 6 재검증](blueprint/audits/2026-11-15_archive_localstore_key_confinement.md)은 잘못된 키 타입의 명시적 거부, 루트와 접두어가 같은 외부 경로, 실제 CSV의 조작 해시와 해시 검사 우회 시에도 파일 읽기 전 차단을 검증한다. P02·P03의 로컬 도구 finding 완료 증거이며 실제 수집·트윈·화면·첫 출시 완료 판정은 바꾸지 않는다.

[Audit 6 워크플로 검증](blueprint/audits/2026-11-15_sources_workflow_secret_scope.md)은 기존 단계별 시크릿과 CI 읽기 권한을 재검증하고, 버킷 `vars.*`를 작업 `env`로 전달하도록 수정했다. 실제 소비 스크립트의 인자 보존·셸 주입 방지와 직접 삽입 회귀를 로컬에서 검사한 P03 기반 도구 증거이며, P03 전체·첫 출시 완료를 뜻하지 않는다.

`sources.yml`의 두 checkout은 자격 증명을 저장하지 않으며, 두 pip 설치는 전이 의존성까지 버전과 SHA-256이 고정된 wheel을 사용한다. 목록 검사에서 예산 중단으로 종료 코드 4가 반환되면 재현 단계가 건너뛰어지고 생성된 보고서는 업로드 대상으로 남는다. [Audit 7 워크플로 로컬 검증](blueprint/audits/2026-11-20_sources_yml_secret_scope.md).

현재 엔진 빌드 식별자와 코드 수치 검사는 `python3 -I tools/blueprint_counts.py`이며 일반 CI에서 실행한다. 변경 시 `--write`로 아래 표만 갱신한다. 어휘 전체 수·목록은 §6의 생성 문서와도 대조한다. [Audit 2 수치·누락 현황 검증 증거](blueprint/audits/2026-10-27_blueprint_11_counts.md). [Audit 3 재검증](blueprint/audits/2026-10-28_blueprint_s11_refresh.md)은 ADR-0014의 규칙 수 정정과 §6·§7.3·§9.2·§11의 현재 코드·결정 이력 대조를 기록한다. [Audit 5 재검증](blueprint/audits/2026-11-10_blueprint_s11_refresh.md)은 손으로 적은 시험·규칙·축 수와 원장 범위, `infra/r2/BUDGET.md` 경로, 상단·§11 날짜, R2 전환 뒤 남은 S3 문구를 자동 생성 표·현재 코드와 다시 대조한 결과를 기록한다.

<!-- blueprint-counts:start -->
현재 엔진 빌드 식별자와 등록 수(자동 생성). 평가 결과와 릴리스 매니페스트는 `ENGINE_VERSION`을 기록한다. Cargo 패키지 버전과 규칙 DSL 판은 별도로 관리한다. Rust는 `onjeon-rules-engine`만 세며, 단위·통합 시험과 doctest를 구분한다. 무시된 시험도 등록 수에 포함하며 통과·출시 판정은 실행 증거에서 확인한다.

| 항목 | 현재 값 | 대조 원천 |
|---|---:|---|
| 엔진 빌드 식별자 | `0.2.2+snapshot-json-1` | `packages/rules-engine/src/lib.rs`의 `ENGINE_VERSION` |
| Rust 단위·통합 시험 | 304 | `cargo test -p onjeon-rules-engine -- --list` |
| Rust 문서 시험(doctest) | 3 | 같은 Cargo 목록의 `Doc-tests` |
| 실제 조항 규칙(fixture_only) | 11 | `tools/validation_check.py`의 `current_rules()`와 `tools/rule_fixture_catalog.py` |
| 검증 자료 변조 시험 | 56 | `tools/validation_check.py`의 `mutations()` |
| 공유 어휘 축 | 55 | `packages/schemas/vocabulary.json`의 `axes` |
<!-- blueprint-counts:end -->

[Audit 8 현황 대조와 재실행](blueprint/audits/2026-11-30_blueprint_status_refresh.md)에 현재 등록 수, 실행 결과와 결정 근거를 기록했다. 이전 결과는 [Audit 7 현황 대조](blueprint/audits/2026-11-20_blueprint_drift_refresh.md)에 있다.

L6 Audit 2의 [초기 검증 기록](blueprint/audits/2026-10-26_engine_duplicate_json_keys.md)에는 런타임 적용이 보류된 이력이 있다. 이번 변경은 `Rule::from_json_str`과 `twin-runtime::load_rule_artifact`가 모두 원본 바이트를 `strict_json::from_slice`로 읽도록 한다. 중복 키는 외부 입력 선언을 분리하기 전에 거절한다. P08·P14의 실제 릴리스와 화면 수락 여부는 별도로 확인한다.

§11 갱신 절차: ADR·DEC 변경마다 위 상태·관문을 검토한 후 `python3 -I tools/blueprint_status.py --write`를 실행하고 diff를 확인한다. 아래 색인은 자동 생성하며 직접 수정하지 않는다. 내용 해시는 같은 날짜 안의 기록 수정과 삭제·개명도 검출한다. 확인 명령은 `python3 -I tools/blueprint_status.py`이며 기존 Python CI 전체 시험에도 포함된다.

<!-- blueprint-decisions:start -->
결정 기록 대조일: 2026-12-31 | SHA-256(파일명·내용): `6474bcfca9cb4b41bee8072089dd8fbed7af9bea306a019e480083846cb0fb23`

| 기록 | 전체 파일 색인(상태·조건은 각 원문 참조) |
|---|---|
| ADR (24) | [ADR-0001-기술-스택](decisions/ADR-0001-기술-스택.md), [ADR-0002-합성-픽스처-우선](decisions/ADR-0002-합성-픽스처-우선.md), [ADR-0003-규칙-엔진-단일-구현](decisions/ADR-0003-규칙-엔진-단일-구현.md), [ADR-0004-대상-범위-전-보험사-전-상품](decisions/ADR-0004-대상-범위-전-보험사-전-상품.md), [ADR-0005-계약-가져오기-PDF-단일-경로](decisions/ADR-0005-계약-가져오기-PDF-단일-경로.md), [ADR-0006-AI-검수와-AI-분모-조사](decisions/ADR-0006-AI-검수와-AI-분모-조사.md), [ADR-0007-단일-완성-출시](decisions/ADR-0007-단일-완성-출시.md), [ADR-0008-첫-출시-범위-담보-파악-집중](decisions/ADR-0008-첫-출시-범위-담보-파악-집중.md), [ADR-0009-원구상-복원과-화면-데이터-계약](decisions/ADR-0009-원구상-복원과-화면-데이터-계약.md), [ADR-0010-선택화면과-공개가격-비교](decisions/ADR-0010-선택화면과-공개가격-비교.md), [ADR-0011-설계도-채택과-문서-위계](decisions/ADR-0011-설계도-채택과-문서-위계.md), [ADR-0012-설계도-실행계약과-구현-추적](decisions/ADR-0012-설계도-실행계약과-구현-추적.md), [ADR-0013-전체-대상-목록-우선과-설계-확정](decisions/ADR-0013-전체-대상-목록-우선과-설계-확정.md), [ADR-0014-V1-검증-결과의-설계-반영](decisions/ADR-0014-V1-검증-결과의-설계-반영.md), [ADR-0015-원본-보관소-S3](decisions/ADR-0015-원본-보관소-S3.md), [ADR-0016-원본-보관소-R2](decisions/ADR-0016-원본-보관소-R2.md), [ADR-0017-R2-비용-제한](decisions/ADR-0017-R2-비용-제한.md), [ADR-0018-보험-데이터-지식-기반의-정체성과-범위](decisions/ADR-0018-보험-데이터-지식-기반의-정체성과-범위.md), [ADR-0019-제품-완료와-작업-계약-한정-채택](decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md), [ADR-0020-작업-단계와-V1-관문-정합화](decisions/ADR-0020-작업-단계와-V1-관문-정합화.md), [ADR-0021-첫-출시-최소-접근성](decisions/ADR-0021-첫-출시-최소-접근성.md), [ADR-0022-제품-완료-범위-P20-확장](decisions/ADR-0022-제품-완료-범위-P20-확장.md), [ADR-0023-제품-완료-증거의-출처](decisions/ADR-0023-제품-완료-증거의-출처.md), [ADR-0024-원시-가격-보존과-비교-자격](decisions/ADR-0024-원시-가격-보존과-비교-자격.md) |
| DEC (23) | [DEC-BUNDLE-STATUS](decisions/DEC-BUNDLE-STATUS.md), [DEC-CANON-AUDIT7-CONTRACT-EFFECT](decisions/DEC-CANON-AUDIT7-CONTRACT-EFFECT.md), [DEC-CANON-T-CT-02](decisions/DEC-CANON-T-CT-02.md), [DEC-D-02](decisions/DEC-D-02.md), [DEC-D-03](decisions/DEC-D-03.md), [DEC-D-04](decisions/DEC-D-04.md), [DEC-D-06](decisions/DEC-D-06.md), [DEC-D-07](decisions/DEC-D-07.md), [DEC-D-08](decisions/DEC-D-08.md), [DEC-D-09](decisions/DEC-D-09.md), [DEC-D-10](decisions/DEC-D-10.md), [DEC-D-12](decisions/DEC-D-12.md), [DEC-D-14](decisions/DEC-D-14.md), [DEC-D-15](decisions/DEC-D-15.md), [DEC-D-16](decisions/DEC-D-16.md), [DEC-D-17](decisions/DEC-D-17.md), [DEC-D-18](decisions/DEC-D-18.md), [DEC-O02](decisions/DEC-O02.md), [DEC-O03](decisions/DEC-O03.md), [DEC-O04](decisions/DEC-O04.md), [DEC-O12](decisions/DEC-O12.md), [DEC-O14](decisions/DEC-O14.md), [DEC-O17](decisions/DEC-O17.md) |
<!-- blueprint-decisions:end -->

온톨로지 제안 원본 규칙 2개도 엔진 Cargo 시험에서 직접 로드하고 내용 해시·경계·미확인·결정성을 고정한다. runner 식별 정보와 잠금 파일 사용 검증은 [Audit 4 증거](blueprint/audits/2026-11-03_ontology_rules_in_cargo.md)에 기록한다. `fixture_only` 회귀 검증이며 실제 릴리스·소비자 화면·첫 출시 완료 판정을 바꾸지 않는다.

엔진 공통 시험 하네스는 실제 규칙 파일명과 `rule_id`의 일치를 검사하고, 공유·추가 사례의 알 수 없는 키와 객체가 아닌 `set`을 거부한다. 중복 ID로 규칙이 덮어써지거나 `Set` 오타로 기본 입력만 실행되는 결함의 회귀 검증과 검사 제거 변이 증거는 [Audit 5 하네스 검증](blueprint/audits/2026-11-10_engine_test_harness_guards.md)에 기록한다. P08·P14의 엔진 시험 기반 증거이며 실제 상품 트윈·화면 연결·첫 출시 완료 증거는 별도다.

Audit 6은 하네스의 맵 삽입에서도 중복 `rule_id`를 명시적으로 거부하고, 종신보험 사례의 `rule_ids`를 실제 사례의 규칙 선택과 대조한다. 목록의 빈 값·중복·미사용 항목과 공유 목록 밖을 선택한 추가 사례를 거부하는 회귀·검사 제거 변이 증거는 [검증 기록](blueprint/audits/2026-11-14_engine_fixture_ruleid_uniqueness.md)을 따른다. P08·P14의 `fixture_only` 시험 기반 증거이며 제품 전체 완료 판정은 바꾸지 않는다.

Audit 8은 현행 실제 조항 `fixture_only` 규칙 7개의 `all`·`any` 자식을 하나씩 제거해 68개 변이를 만들고, 변이마다 자격·지급·누락 입력을 대조해 골든 기대값이 어긋나는 사례를 확인한다. 공유 사례만으로는 39개 변이가 살아남았다. [회귀 검증 증거](blueprint/audits/2026-11-27_engine_real_logical_child_mutations.md).

규칙 텍스트 로더는 모든 깊이의 중복 JSON 키(이스케이프 충돌 포함)를 거부하고, 선택적 `example_kind`는 기존 세 문자열만 허용한다. 날짜 부호·빈 규칙 ID의 기존 거부와 I3 doctest의 실제 `E0616` 진단도 함께 재검증했다([Audit 6 로더 검증](blueprint/audits/2026-11-14_engine_loader_tightening.md)). P08·P14의 엔진 기반 증거이며 실제 릴리스·소비자 화면·첫 출시 완료 판정을 바꾸지 않는다.

규칙 로더는 루트부터 깊이 64, 규칙 전체에서 JSON 값 8,192개까지 허용한다. 두 진입점에서 재귀식 파싱과 해시 계산 전에 초과를 거부한다. 기존 빈 ID·부호 날짜 거부와 1900~2199의 109,573일 왕복을 [Audit 8 로더 검증](blueprint/audits/2026-11-27_rule_loader_hardening.md)에 기록했다.

Audit 7의 합성 검증에서 두 rule-0.2 나눗셈의 0 분모는 미확인 금액과 `zero_denominator` 경로를 반환한다. 시나리오 API 계산 어댑터는 이를 `hold`로 표시하고, 사건 목록이 비었다는 확인 출처를 입력 단계에서 구분한다. [결정과 실행 범위](decisions/audit7-unknown-without-blockers.md) · [검증 증거](../tools/evidence/audit7-unknown-without-blockers/README.md).

윤년 말일 계약의 자해 사망 경계(`2028-02-29` → `2030-02-28`)는 현재 clamp·당일 포함 가정에서 질병사망보험금 70,000,000원이 계산된다. 이를 엔진 소유 사례와 회귀 시험에서 **G13-pending**으로 고정했다([Audit 5 증거](blueprint/audits/2026-11-10_engine_flag_g13_wholelife.md)). 원문 날짜 관례는 미확인이며 `fixture_only` 기대값이다. G13 해결·실제 지급 확정·P08·P14 전체 완료를 뜻하지 않는다.

<a id="12-열린-결정"></a>

## 12. 결정 상태와 남은 조건

보험사·상품·표본 선정은 열린 결정이 아니다. 전 대상이 확정 범위이고 표본은 구현자가 고른다(ADR-0013).

§12.1은 DEC·ADR이 정한 범위와 남은 승인·실행 조건을, §12.2는 결정 내용이 아직 정해지지 않은 질문을 요약한다. 상세 상태는 [결정 원장 §3.1](blueprint/DECISIONS.md#31-결정-게이트-기록-dec-)과 [결정 디렉터리 색인](decisions/README.md)의 원문을 따른다. [Audit 4 검증 증거](../tools/evidence/audit4-decisions-ledger-sync/README.md), [Audit 5 §12 동기화 증거](blueprint/audits/2026-11-10_blueprint_s12_sync_decisions.md), [Audit 6 §12·원장 상태 대조](blueprint/audits/2026-11-16_blueprint_s12_decisions_sync.md).

### 12.1 결정 기록에 반영된 사항

각 행은 기록된 결정 범위와 실행 전 충족해야 할 조건을 함께 적는다. 위임 결정은 사용자 확정과 구분하며, DEC 기록의 존재만으로 접근·가동 관문이 열리지는 않는다. [Audit 2 정정·검증 증거](blueprint/audits/2026-10-27_blueprint_open_decisions_stale.md).

| 결정(해결) | 막는 마일스톤·남은 조건 | 결정 내용과 기록 |
|---|---|---|
| 대상 기관 범위(O01) | 전 대상 목록 작성·분모 검증 | [ADR-0018](decisions/ADR-0018-보험-데이터-지식-기반의-정체성과-범위.md)로 해결: 우체국보험 포함(기관 유형 구분), 공제 제외. 포함 범위의 전 상품·특약·과거 판매본을 추적하며 실제 확보·검증은 구현 작업 |
| 동일 조건·묶음 가격 비교(O04) | T-KN-09 release·가격 열 대외 공개 | [DEC-O04](decisions/DEC-O04.md)(자동 개발 루프의 가역 결정·사용자 확정 아님)로 규칙 해결. 조건 차원 누락 없이 단위 정규화 뒤 정확히 일치할 때만 비교, 묶음 배분·차감 금지. I7·I8·K13·묶음 시험 통과 뒤 활성, 가격 열 대외 공개 표시는 D-18(O10) 외부 검토 담당 지정 뒤 |
| AI 제공자 구성(서로 다른 모델 계열 2개 이상) | T-OP-03 start·T-KN-06/T-OP-02 real_data·T-OP-02 merge | 구성 결정됨. ADR-0006 이행 조건; 위임 결정 DEC-D-02, 사용자 확정 대기([DEC-D-02](decisions/DEC-D-02.md)). 공개 약관·공시 지식 검수: 작성=claude, 승인=비-claude X, 레드팀=별도 비-claude Y. Y 확보 전에는 X의 다른 모델·프롬프트를 쓰고 3계열 미달(degraded)을 기록한다. 업체·모델 ID는 미고정. 남은 조건: 비-claude 접근 확인·월 한도 확인, 접근 확인 뒤 게이트 등록 또는 접근 확인을 별도 real_data 게이트로 분리. T-OP-03 실측은 접근 확인·등록 전 발송 금지. T-KN-06·T-OP-10의 모의 시험·병합은 D-02 등록 전에 허용한다. T-OP-02 병합에는 D-02 등록과 실제 관통 증거 감리 필요 |
| 정책 소유자 지정(AI 승인 임계값·사고 시 중단) | O06·D-19 임계값 확정 | 소유자 결정됨. 사람의 유일한 역할; 위임 결정 DEC-D-02, 사용자 확정 대기([DEC-D-02](decisions/DEC-D-02.md)). 정책 소유자=사용자 본인 1인. AI 승인 임계값·모델 구성 변경·사고 시 중단·재개를 담당하며 중단은 자동·누구나 가능, 재개는 소유자만 한다. 임계값 수치는 미정(O06·D-19): T-OP-03 실측 뒤 소유자 확정, 그 전 불일치는 hold |
| 서비스 실행 클라우드 | M3·T-OP-07·T-OP-11 start·S3 이후 환경 | [DEC-D-03](decisions/DEC-D-03.md)(위임 결정·사용자 확정 아님)로 결정됨: S0~S2 로컬 Docker Compose, 운영 환경은 S2 실측 뒤 별도 결정. Cloudflare는 우선 검토 대상만. 공급자·지역·DB·비용은 미정이며 스테이징·그림자 비교·리허설은 운영 환경 결정 전 차단. 원본·파생 보관소는 Cloudflare R2로 확정(ADR-0016, §7.2) |
| DSL 의미론(O12) | T-TW-04·T-TW-05 release | 의미론 결정은 해결, 실행·출시 조건은 잔여. 실손·이력·범위 금액과 기준값 비교·시각: [DEC-O12](decisions/DEC-O12.md)(위임 결정·가역·사용자 확정 아님, 잠정 개발 기준; Fable 5.1, 2026-10-15). 소유자 확정 근거 없음. T-TW-04·T-TW-05의 O12 `release` 게이트만 해당한다. 설계·합성 시험·병합은 허용하며 M2 전체 개발을 막지 않음. `decisions_recorded`의 O12 등록은 별도이며, 등록은 해당 release 게이트만 해제하고 등록만으로 S6 충족 아님. S6는 연산별 allow-list 등록·스키마 거부 시험, 경계·unknown·range 합성 시험, 변이 시험, 실제 표본 1건 이상(T-KN-08), 바이트 동일 결정성, 끊김 없는 trace evidence_ref 근거 사슬을 요구한다. 미충족 연산은 병합해도 capability-blocked로 유지하고 원문 설명만 제공한다(미지원 계산의 자유 생성 대체 금지). |
| "필요한 돈" 기본값 출처 | T-KN-14 release·O05 | [DEC-D-08](decisions/DEC-D-08.md)(위임 결정·사용자 확정 아님)로 결정됨: 첫 출시 defaults_enabled=false, 금액은 user_assumption만. 출처·범위·동결 릴리스가 있는 비편집 기준만 조건부 적용. 기본값·편집 기준은 별도 소유자 결정. O05는 남으며 가정 누락은 hold |
| 사건 입력·청구 안내 | T-AP-08 merge | [DEC-D-06](decisions/DEC-D-06.md)·[DEC-D-07](decisions/DEC-D-07.md)(위임 결정·사용자 확정 아님)로 결정됨: PDF만·사진 없음, 사건 사실은 사용자 진술·질병 코드는 미확인. 진단서 입력은 별도 ADR. 청구 서류·기한·보험사 공식 채널은 조항 근거로 안내만 하며 대행·전송·연계 금지. 게이트 등록·구현 검증은 별도 |
| 정보 공백 외부 문의 | T-KN-11 merge·실제 발송 | [DEC-D-14](decisions/DEC-D-14.md)(위임 결정·사용자 확정 아님)로 결정됨: 첫 출시에 공백 관리·초안 생성·회신 보존·주장별 평가 포함. 온전 명의·AI 작성 보조 명시, 사용자 승인 뒤 사람이 수동 발송. 자동 발송 금지. 게이트 등록·구현·발송 승인은 별도 |
| 소비자 이해도 시험(O07) | T-UX-01 start·출시 검증 | [DEC-D-16](decisions/DEC-D-16.md)(위임 결정·사용자 확정 아님)로 결정됨: U1~U7, 탐색 8~12명·새 참가자 확인 12명 이상, 과제별 80%/90%·동일 오해 3명 이상 시 실패. 첫 세션 전 PREREG 고정. 실제 시험·확인 회차 통과는 미완료 |
| 첫 출시 최소 접근성 | 기존 T-OP-08 출시 판정에 소유자 답과 P19 증거 첨부 | [ADR-0021](decisions/ADR-0021-첫-출시-최소-접근성.md#사용자-확정)은 가역적 위임 기준이다. 소유자가 제3부 §51.4 교체를 확정·수정·거부하면 ADR·BLUEPRINT·원장·관련 계약에 답을 반영한다. 확정 전 §7.2에 따라 개발·검증을 진행한다 |
| 개인자료 외부 AI·삭제 정책(O08·O09) | T-PS-01~03 real_data·출시 | [DEC-D-17](decisions/DEC-D-17.md)(위임 결정·사용자 확정 아님)로 결정됨: 학습 미사용·보존 최소·처리 지역 확인과 별도 동의, 백업 보존 기한은 지원되는 가장 짧은 기간으로 정해 삭제 안내에 명시. 제공자 조건·동의 구현·기간 값은 미완료, 그 전 합성 자료만. 실제 개인·민감 자료 외부 전송 금지 |
| 소스별 수집·재사용 조건(O02) | T-DT-06 real_data·어댑터 가동 | [DEC-O02](decisions/DEC-O02.md)(위임 결정·사용자 확정 아님)로 결정됨: 소스별 조건·한도 확인·기록 뒤 가동. 제한 우회·미확인 대량 조회 금지. 구체 조건·한도 확인과 게이트 등록은 별도 |
| 원본·파생 보관소(O13) | 버킷 잠금(O14) 승인·적용, 수집에는 O17·O19와 ADR-0017 적용 | 보관소 선택은 [ADR-0016](decisions/ADR-0016-원본-보관소-R2.md)의 Cloudflare R2로 해결. 2026-10-09 원본 58키·파생 v2 61키 보존 및 다시 받은 파일의 바이트 일치는 당시 관측이다. 기존 토큰 사용은 아래 D-04 결정을 따른다. [결정 원장](blueprint/DECISIONS.md#3-결정-상태와-남은-차단-조건) |
| R2 기존 토큰 사용(D-04 해결) | 실행 전 환경·비용 점검 | [DEC-D-04](decisions/DEC-D-04.md)·[위험 수용 기록](blueprint/audits/2026-11-10_d04_token_risk_acceptance.md)으로 해결: 준태님(소유자)의 2026-10-13 17:53 KST 결정, 2026-11-02 확인, 2026-11-10 재확인. 기존 R2 토큰은 폐기하지 않는다. 재발급 없이 ONJEON box secrets env에서만 읽고 값 출력·로그 금지. D-04 차단 제거. O14·O17·D-02·O19·ADR-0017은 별도 관문 |
| 대량 자동 수집 관문(O17): 원장 체크포인트, 버킷 잠금, 실행 환경·동시성·예약 실행 통제 등 | 대량 자동 수집 | [DEC-O17](decisions/DEC-O17.md)(위임 결정·사용자 확정 아님)로 결정됨: 기본 운영 범위 결정, 대량 자동 수집 차단 유지. 체크포인트·O14·토큰 재발급·청구 대조·실제 R2 검증은 잔여. 그 전에는 지정 환경 하나·동시 1개·수동 실행, 고정 키 작업만. 원장 기록 상한 100(ADR-0017, infra/r2/BUDGET.md §6) |
| R2 버킷 잠금 대상·기간·해제 권한(O14) | 버킷 잠금 적용 | [DEC-O14](decisions/DEC-O14.md)(위임 결정·사용자 확정 아님)로 결정됨: 조건부 쓰기·삭제 명령 없음·별도 사본의 기본값. 기간·잘못 잠긴 객체 처리·ledger/ 보호·파생 버킷 선택 미정. 승인 전 적용 금지, 무기한 잠금 금지. 잠금 미적용·객체 삭제 가능 상태 유지 |
| 소비자 앱 원문 이미지·발췌 표시(D-12·O16) | 앱 표시 플래그·T-AP-02/T-OP-07 release 게이트 등록, 다음 원문 발췌 추가(공개 저장소, O16 잔여) | [DEC-D-12](decisions/DEC-D-12.md)로 앱 표시 범위 해결: 소비자 앱의 원문 이미지·발췌 표시 허용(준태님, 2026-10-14 07:23 KST, 선택 C). 외부 검토 없음, 법적 위험은 소유자가 감수. 표시 플래그가 꺼져 있으면 조항 참조·출처 링크까지만 표시한다. 기존 발췌·Git 이력 유지. 공개 저장소의 새 원문 발췌 추가는 승인하지 않음. 저장소 공개 범위·그 밖의 재배포 조건은 남음 |
| 외부 검토 담당 지정 요건(D-18·O10) | 대외 출시 | [DEC-D-18](decisions/DEC-D-18.md)(위임 결정, 2026-10-15)로 결정됨. 추천·가격 비교·향후 상담의 적용 요건에 대해 대외 출시 판정 전에 외부 검토 담당을 지정한다. 외부 검토 담당은 아직 지정되지 않았다. 가격 열 대외 공개 표시는 D-18(O10) 외부 검토 담당 지정 뒤이며, 그 전에도 저장·비교 자격 판정·내부 개발 화면은 허용한다. 동일 조건·묶음 규칙(O04)은 [DEC-O04](decisions/DEC-O04.md)로 기록됐다. 공개 가격은 첫 출시 범위에서 빠지지 않는다(ADR-0010). 이 행은 법적 판단이 아니다 |

### 12.2 아직 결정되지 않은 사항

아래 항목은 질문의 내용이 아직 결정되지 않았다. 담당과 관문만 기록한 O03도 여기에 포함한다. 각 시점 전에 결정·승인을 남기며, 그 전 허용 범위는 아래 행과 결정 원장 §3의 O01~O19를 따른다.

| 항목 | 시점 | 비고 |
|---|---|---|
| 질병·담보 라벨 사전 v1·코드 개정판 매핑(O03) | M1 완료 전 | [DEC-O03](decisions/DEC-O03.md)는 담당·관문만 기록, 사전 내용 미정. T-KN-05 작성·검토, T-KN-08 소비. 후보 추출 허용, 정의 불명확 정규 라벨 승격 금지 |
| 재추출·hold·stale·지연 임계값과 비용 상한(O06) | M3 파일럿 후·출시 전 | T-OP-03 실측 뒤 소유자 확정(D-19). 측정 허용, SLA 달성·최신성 과장 금지 |
| JSON Schema·OpenAPI·타입·오류 코드 v1(O11) | M1 완료 전 | 문서·픽스처 허용, 팀별 임의 enum·금액 단위 금지 |
| 개인 계약의 누락 상품을 수집 영역에 알리는 동의·최소화 기준(O18) | 개인 계약 자료를 수집 입력으로 쓰기 전 | 자동 전달 없음. 회사명·상품명도 개인 계약에서 추출한 정보(ADR-0018 §6) |
| 색 토큰, 시안 추가 요소 C2~C4·C7 | M5 | 화면 설계서 §13 |
| 공개 웹 도메인·명칭 | 출시 | 개발을 막지 않음 |
| 국내 IP 수집 실행 환경(O19) | T-DT-04 실데이터 열거(M3) | 준비·비용은 준태님. 그 전에는 픽스처·확보한 공시 진입점 8곳으로 어댑터 개발·시험만. 해외 샌드박스 결과로 상품·문서 분모를 주장하지 않는다 |
| 레포 분리 전 통합 계약(O15) | 레포 분리 | §9.4 |

## 13. 실행 계약과 요구사항 추적 (ADR-0012·0019)

[시스템·데이터·수락 계약](blueprint/SYSTEM_CONTRACT.md)은 소스 조사·라벨링·가격·개인 적용·API·삭제·릴리스의 세부 기준이다. [요구사항 추적표](blueprint/REQUIREMENTS.md)는 소비자 요구 26개를 데이터·화면·수락 사례와 연결한다. [결정 원장](blueprint/DECISIONS.md)은 문서 충돌과 미정 항목의 책임·결정 시점·차단 범위를 관리한다. §12의 간략 목록에서 누락된 결정도 원장 §3의 전체 O 항목을 적용하며, 해결된 범위와 남은 차단 조건을 구분한다.

A·Q·L·I·M을 대체하지 않는다. PR에는 관련 체계와 R 요구 ID, 실제 검증 증거를 함께 적는다. 규칙 엔진 테스트 통과는 실제 약관·가격 정확도나 사용성 검증 완료가 아니다. §11의 2026-10-09 테스트 수는 역사적 보고 기준이고, 현재 등록 수는 §11의 자동 생성 표, 재실행 결과는 §11에 연결한 갱신 검증 증거에서 확인한다.

[09_제품목적_대응표](blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)는 P01~P20의 제품 목적·작업·완료 증거를 연결하고, [tasks.json](blueprint/proposals/설계검토_결과/tasks.json)은 데몬 작업 소스와 개별 `done_criteria`·`required_test_ids`·`tests`를 고정한다([ADR-0019](decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md)). §0.1 위계 아래 §9.5의 T-OP-08·`purpose-rows-all-closed`로 제품 완료를 판정한다. `common_done_criteria`의 공통 PR 의무는 채택하지 않는다. 완료 범위·증거 기준 변경은 새 ADR과 §7·§9·이 절·결정 원장 및 두 계약을 함께 갱신하며 상위 계약과 충돌하는 제안은 D-21 경로를 따른다.

[ADR-0020](decisions/ADR-0020-작업-단계와-V1-관문-정합화.md)의 단계 대응은 §9.6, V1 비대체는 §9.2, T-TW-02의 로컬 엔진·픽스처 한정 예외는 §9.1·§9.3을 따른다. 두 계약의 작업 완료·제품 완료 판정에도 같은 제한을 적용한다.

[ADR-0021](decisions/ADR-0021-첫-출시-최소-접근성.md)의 접근성 기준은 §7.2, 실제 화면 증거는 §9.5와 09 P19, 검증 담당은 tasks.json의 T-MB-03·T-WB-01·T-UX-01을 따른다.

[ADR-0022](decisions/ADR-0022-제품-완료-범위-P20-확장.md)는 09의 완료 범위를 P01~P20으로 확장하고 P20의 개인정보·복구 요구(R19·R20·R22·R23)와 담당 과제를 연결한다. ADR-0019·ADR-0020과 결정 원장 BP-D-23의 완료 행 수 문구를 같은 범위로 맞추며, 행 전체 제외는 승인된 범위 근거 없이는 허용하지 않는다.

[ADR-0023](decisions/ADR-0023-제품-완료-증거의-출처.md)은 P04·P06·P07·P08·P10을 닫는 데 필요한 행별 원문·검수·표본·관찰 기록을 정한다. 결정 원장 BP-D-24, 09의 완료 증거 열과 작업 계약 T-KN-08·T-OP-08에 반영한다.

제품 과제의 `시험 …` 설명은 실행 증거가 아니다. 각 과제의 `tests`·개별 완료 기준에
필수 ID 검사 명령을 두고, 과제별 등록과 실제 시험 실행을 함께 검사한다.
등록·함수 누락, 중복·미등록 ID, skip·예상 실패·빈 시험은 실패다.
[Audit 6 필수 ID 실행 검사](blueprint/audits/2026-11-17_prose_test_coverage_guard.md)는
검사 방법을 설명하며 미구현 과제·P행·첫 출시 완료를 뜻하지 않는다.
