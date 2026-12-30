# 보험회사 수집 대상 목록 (분모 최상위) — 1차 조사

> 상태값은 `packages/schemas/vocabulary.json`(축 `entity_evidence`, `host_access`, `acquisition_status`)을 따른다. 원래 조사 표기는 `tools/registry_normalize.py`로 정규화했고 원문 접근 결과는 `*_detail` 열과 `access_log.csv`의 `result` 열에 남아 있다.

`python3 tools/vocab_check.py`가 CI에서 `data/registry/*.csv`의 상태 열을 각 축의 현행 코드와 대조한다. 폐기된 기관 상태 열, 필수 상태 열 누락, 다른 축의 값·빈 값·과거 별칭과 잘못된 CSV 구조는 실패한다. `result`·`*_detail`·메모 등 원문 증거는 상태 코드로 해석하지 않는다.

`python3 -I tools/registry_check.py`도 CI에서 실행한다. 기관·출처 ID의 중복·빈 값, `listed_in`의 출처 참조, 접근 목적과 회사 페이지 출처 ID의 기관 참조를 검사하고 위 상태값 검사를 재사용한다. 보험사의 FISIS 출처를 기관별 대조표와 비교하고, `listed_in`의 발행 기관 수로 근거 등급을 검산한다. 접근 결과는 원문 `result`·`*_detail`, 기관별 마지막 홈페이지·리다이렉트/공시 접근 기록과 대조하며 회사 페이지 출처는 URL·관측 시각·원래 결과까지 접근 로그로 추적한다. `source:*.html` 같은 조사 산출물 이름은 출처 ID로 해석하지 않는다. 검사기는 CSV를 수정하지 않으며 메모의 의미나 원문 보관·상품 분모 완성을 증명하지 않는다. [Audit 6 정정·회귀 증거](../../docs/blueprint/audits/2026-11-16_registry_csv_ci_check.md).

같은 CI 단계에서 2026-10-09 기관 원장 53·16·49행과 출처 66건·요청 98건, 2026-11-10 출처 9건·요청 14건을 검사한다. `entity_evidence=seed`는 `listed_in`이 비어 있어야 하고 분모(`in_denominator=true`)에 넣을 수 없다. 비시드 행의 `listed_in`에는 1차 HTTP 200 목록 출처 10건(KLIA·KNIA·KIDI·DART)을 허용한다. `insurers.csv`에 한해 대조표에서 해당 보험사와 연결된 FISIS 목록도 필수로 포함한다. DART와 FISIS는 금융감독원 1곳으로 세며, 서로 다른 기관 수가 `one_source`·`two_or_more_sources`와 일치해야 한다. `python3 -I tools/registry_check.py --access-digests`는 `http_code=200`, `host_access=reachable`인 68행의 SHA-256과 근거를 CSV로 출력한다. 응답 본문 해시 63건은 출처 원장 또는 감독당국 요청 기록과 연결된다. 같은 URL을 쓰는 요청은 기록된 목적이나 POST 인자로 구별하고, 접근 행의 `purpose`·`host`·`final_url`과 성공 결과를 `sources.csv`의 리다이렉트 기록(`final_url=...`) 및 감독당국 요청 기록 14건(기대하는 `(method, url, post_data)` 14건이 각각 정확히 한 번씩 기록된 출처 9건과 비출처 탐색·메타 요청 5건 포함)과 대조한다. 원래 응답 본문 해시를 확인할 수 없는 탐색 요청 5건에는 `access_record_only`로 원래 접근 기록의 해시를 표시한다. [Audit 8 원장 무결성 검증](../../docs/blueprint/audits/2026-11-28_registry_integrity_test.md).

별도 원장 디렉터리의 기관·출처 ID와 접근 목적 참조만 검사하려면 `python3 -I tools/registry_check.py --registry-dir data/registry`를 사용한다. 이 모드에서는 헤더만 있는 접근 로그를 허용한다. CI의 기본 검사는 위의 행 수와 접근 근거도 검증한다. [Audit 3 ID 정정과 빈 접근 로그 회귀 검사](../../docs/blueprint/audits/2026-10-28_registry_id_mismatch_and_check.md).

조사 시각: 2026-10-09 04:21–04:36 UTC (이 샌드박스 환경, 해외 IP 경유)
상태: **기관 근거 목록과 초기 상품 목록 관측**. 전 보험사·전 판매본·전 특약의 분모는 미확정이다.

`DATA_PIPELINE_CONTRACT.md` §1의 `SourceRegistry` / `DiscoveryManifest` / `ExpectedDocument` 중 **회사 축**과 출처별 초기 상품·문서 후보를 다룬다. 출처가 확인된 기관 행은 실제로 가져온 페이지를 참조하며 해당 응답 해시는 `sources.csv`에 있다. 원문 HTML은 저장소에 넣지 않았다(샌드박스 scratchpad에만 있음).

## 파일

| 파일 | 내용 |
|---|---|
| `insurers.csv` | 협회 **현행** 목록(KLIA 회원사, KNIA 정회원·준회원·비회원사)에 있는 보험회사 53곳. 기관 분모에 53곳 모두 포함 |
| `cooperatives_and_others.csv` | 공제조합·우체국보험·한국무역보험공사 16행(시드 1 포함). 기관 분모에는 우체국보험 1곳 포함 |
| `excluded_or_historical.csv` | 현행 협회 목록에 없는 49행. 과거 판매본 추적 대상, 기관 유형·승계 이력 확인 대상, 범위 밖 기관을 행별로 기록 |
| `sources.csv` | 근거로 등록한 응답 75건과 응답 본문 SHA-256. 목록 출처, 일부 탐색용 페이지, 회사 홈페이지·공시 페이지와 2026-11-10 감독당국 재조회 9건 포함 |
| `source_fetch_hosts.json` | `verify_sources.py detect`의 명시적 호스트 허용 목록. HTTPS·같은 출처 리다이렉트·robots 제한을 함께 적용한다 |
| `access_log.csv` | 기록한 요청 112건(실패 포함)과 결과 분류. 2026-11-10 감독당국 재조회 14건 포함 |
| `product_discovery.json` | 2026-11-19(KST) 재조회에서 확인한 출처별 DiscoveryManifest와 상품·특약 관측행, ExpectedDocument 후보 |
| `authority_crosscheck_2026-11-10.csv` | FISIS·파인 보험회사 목록과 `insurers.csv`·`excluded_or_historical.csv`의 기관별 대조 결과 57행 및 조회 출처 ID |

`excluded_or_historical.csv`는 기존 기관 ID·출처·관측 시각·조사 메모를 보존하고 `disclosure_status`와 `product_list_status`를 추적한다. `notes`는 `observed_at` 당시 조사 기록이며 이후 확인한 승계 이력은 별도 열에 있다. 과거 `status` 열의 `entity_evidence` 전환은 [Audit 2](../../docs/blueprint/audits/2026-10-27_registry_excluded_not_normalized.md)에서 완료했다. 현재 49행은 `two_or_more_sources` 2, `one_source` 47이다. 범위와 승계 기록의 검증은 [Audit 8](../../docs/blueprint/audits/2026-11-28_historical_insurers_normalize.md)에 있다.

`source_fetch_hosts.json`은 `sources.csv`의 URL, `insurers.csv`의 홈페이지·공시 URL,
우체국보험 홈페이지와 V1 법령 표본(`fss_std_terms_byl15`, `www.law.go.kr`)의 정확한 호스트를
명시적으로 등록한다. HTTP로 기록된 홈페이지도 호스트만 등록하며 실제 요청은 HTTPS만 허용한다.
표본 URL 추가만으로 호스트가 자동 허용되지 않는다. 새 출처는 근거를 확인해 목록을 따로 수정한다.
서브도메인·접미사·말미 점은 자동 허용하지 않는다. 등록된 다른 호스트로의 리다이렉트도 거부한다.
이 목록은 접근 성공·상품 범위 편입·수집 실행 승인을 뜻하지 않으며 robots 보류를 해제하지 않는다.
기존 `--raw file://…` 로컬 보관소 재현은 네트워크 출처 허용 목록과 별개다.

`insurers.csv`의 협회 소속과 홈페이지 관련 열은 다음과 같다.
- `in_current_assoc_list`: KLIA·KNIA 현행 목록에 있으면 true(이 파일에서는 전부 true).
- `home_url`, `home_access`: 공시실 URL을 못 찾았을 때도 크롤 계획에 쓸 수 있게, 회사 홈페이지 접속 결과를 남긴다. `A -> B`는 JS·메타 리다이렉트를 한 번 더 따라간 결과다.

## 범위 (ADR-0018, 2026-10-10)

V0 기관 분모는 `insurers.csv`와 `cooperatives_and_others.csv`의 행 중 `in_denominator`가 소문자 `true`인 행으로 만든다. `false`는 제외이며, `scope_adr`는 각 행의 결정 근거 `ADR-0018`을 담는다. 우체국보험(`public-epost`)의 `sector=other`, `in_current_assoc_list=false`는 기관 분류와 협회 소속을 나타낸다. V0 기관 분모는 보험사 53곳과 우체국보험 1곳, 총 54곳이다.

저장소 루트에서 `python3 -I tools/registry_check.py --denominator`를 실행하면 과거 보험사 원장을 포함한 전체 원장을 검증한 뒤 V0 기관 ID를 한 줄에 하나씩 출력한다. 원장에 오류가 있으면 종료 코드 1을 반환하며 기관 ID 출력은 비운다. CI의 기본 검사도 두 열의 누락과 ADR-0018에 어긋나는 값을 거부한다.

T-DT-04는 과거 보험사 원장의 `historical_product_scope`도 읽어 상품·특약·판매본을 열거한다.

| 행 | 범위 | 확보율 분모 | 이유 |
|---|---|---|---|
| `insurers.csv` 53곳 | 기관 추적 대상. 개인보험 상품이 대상 | 대상 상품군의 판매본 | 보험사의 개인보험은 포함 |
| 그중 재보험 전업사 8곳, 서울보증보험 | 기관은 추적. 개인보험 대상 상품이 없으면 0과 근거를 기록 | 대상 상품 0이면 분모 기여 없음 | 기관 누락과 대상 상품 없음을 구분(구현자 해석) |
| 과거 보험사 `in_scope` 10곳 | 과거 개인보험의 상품·특약·판매본을 추적. 보유계약과 승계 포함 | 상품 범위와 판매본을 확인한 뒤 편입 | 원판매사 ID로 추적하고, 확인된 승계 기관 ID를 공시 탐색 후보로 연결 |
| 과거·제외 목록 `review_required` 33곳, `out_of_scope` 6곳 | 각각 근거 확인 대기, 범위 밖 | 확인 대기는 별도 공백으로 공개. 범위 밖은 제외 | DART 분류·현행 협회 등재 여부와 상품 범위 판정은 별개 |
| `public-epost` 우체국보험 | **포함**. 기관 유형은 보험사와 구분 | 포함 | 사용자 결정 |
| 공제 13곳 + 농협(구 공제) 시드 | **제외** | 제외 | 사용자 결정. NH농협생명·NH농협손해보험은 보험사로 포함 |
| `public-ksure` 한국무역보험공사 | 제외 | 제외 | 기업 대상 정책보험, 개인보험 상품군 아님(구현자 해석) |
| 단체보험·퇴직연금·자동차보험 상품 | 제외(후속 통합) | 제외 | 사용자 결정. 개인연금보험은 포함 |

"전 상품"은 위 포함 범위 안의 전 상품·전 특약·과거 판매본이다. 일부 회사나 최신 상품만 수집하지 않는다.

## 방법

1. 목록 출처를 가져와 회사명을 파싱했다(python3 stdlib, 정규식).
2. 회사마다 출처별 표기(예: KLIA "iM라이프생명", KIDI "DGB생명", DART "아이엠라이프생명보험")를 수작업 매핑표로 묶었다. 빌드 스크립트는 매핑한 표기가 실제로 파싱된 목록에 있는지 검사하고, 없으면 실패한다. 그래서 출처에 없는 회사가 들어갈 수 없다.
3. 근거 등급은 출처를 발행한 **기관 단위**로 판정한다. KLIA·KNIA의 회원사 목록과 공시실은 각각 협회 1곳으로 센다. 보험사 원장에 연결한 FISIS와 기존 DART 출처는 금융감독원 1곳으로 센다.
   - `two_or_more_sources`: 서로 다른 기관 2곳 이상에 있음.
   - `one_source`: 1곳에만 있음.
   - `seed`: 가져온 페이지에 없음. 기억에만 근거한 후보이며 `listed_in`이 비어 있다.
4. 회사 홈페이지에 한 번씩 접속했다(같은 호스트 요청 사이 1초 이상, 일반 User-Agent, 쿠키는 저장만 함). 정적 HTML의 메뉴 링크에서 상품공시 경로를 찾으면 그 URL에 다시 접속해 제목과 본문의 "상품공시/약관" 문구를 확인했다. 우회 헤더, 미러, TLS 검증 해제는 쓰지 않았다.
5. `foreign_branch=true`는 출처의 명칭이나 주소에 "한국지점", "(지)" 표기가 있을 때만 확정값이다. 외국 재보험사 중 표기가 없는 곳은 추정값이고, 해당 행의 notes에 "추정값"이라고 적었다.

## 집계

### insurers.csv (53)

| sector | two_or_more_sources | one_source | 계 |
|---|---|---|---|
| life | 22 | 0 | 22 |
| non_life | 22 | 0 | 22 |
| reinsurance | 8 | 0 | 8 |
| guarantee | 1 | 0 | 1 |
| **계** | **53** | **0** | **53** |

- 외국 지점(`foreign_branch=true`): 11곳. 6곳은 명칭·주소의 "한국지점"/"(지)" 표기로 확정했다(미쓰이스미토모, AGCS, FM Global, Starr, RGA, 스위스리). 5곳은 표기가 없는 외국 재보험사의 추정값이다(뮌헨, 제네럴, SCOR, 퍼시픽라이프리, 하노버). AIA생명과 에이스아메리칸 같은 외국계 회사도 명칭에 지점 표기가 없어 false로 두었고, 확인이 필요하다.
- 생보 22곳은 KLIA 정회원 20곳과 준회원 생보사 2곳(IBK연금보험, 교보라이프플래닛)이다. KLIA 공시실 경영공시 목록 22곳과 정확히 일치한다. 22곳 모두 KIDI 링크 목록과 DART에도 있다.
- 손보 22곳은 KNIA 정회원 중 원수 손보사 14곳(코리안리·서울보증 제외), 준회원 1곳(에이스아메리칸화재해상), 비회원 손보 7곳(미쓰이스미토모 한국지점, AGCS 한국지점, FM Global 한국지점, Starr 한국지점, 퍼스트어메리칸권원보험, 예별손해보험, 마이브라운반려동물전문보험)이다.
- 1차 조사에서 KNIA 비회원사 목록에만 있던 10곳은 FISIS 확인을 반영해 `two_or_more_sources`로 갱신했다. 외국 재보험사 6곳, FM Global, Starr, 퍼스트어메리칸권원, 마이브라운이 여기에 해당한다.
- 재보험 8곳: 코리안리(KLIA 준회원·KNIA 정회원), RGA 한국지점(KLIA 준회원·KNIA 비회원), 그리고 KNIA 비회원 6곳(뮌헨, 제네럴, 스위스리, SCOR, 퍼시픽라이프리, 하노버)이다.

### cooperatives_and_others.csv (16)

- KIDI '유사보험(공제조합)' 13곳: 수협공제, 신협공제, 새마을금고공제, 전국버스·화물자동차·택시·개인택시공제조합, 건설공제조합, 한국교직원공제회, 한국해운조합(공제), 자본재공제조합, 한국조선공업협동조합, 엔지니어링공제조합. 모두 `one_source`다.
- KIDI '공영보험' 중 우체국보험(`one_source`)과 한국무역보험공사(KIDI와 DART, `two_or_more_sources`)를 넣었다.
- `seed` 1행: 농협(구 농협공제). 가져온 어떤 페이지에도 별도 항목이 없다. 기억으로는 공제사업이 NH농협생명·손보로 이관됐다고 알지만, 출처로 확인하지 않았다.

### 공시실 URL

53곳 중 **8곳**만 상품공시 URL을 찾아 200 응답을 확인했다: AIA생명, BNP파리바카디프생명, 교보라이프플래닛, 처브라이프생명, 흥국화재, DB손보, 에이스아메리칸(Chubb), 미쓰이스미토모 한국지점. 나머지 45곳은 `disclosure_url`이 비어 있고 `disclosure_access=not_checked`다. 이유는 notes에 있다.

이 8곳은 `disclosure_access=reachable`일 뿐 원문 보관 완료가 아니다. `disclosure_status`는 `acquisition_status` 축을 유지하므로 `reachable`을 넣지 않고, 보관 작업 전인 `unqueried`와 `disclosure_gap_reason`에 접근 확인·무결성 검사·불변 보관 전이라는 사유를 남긴다. 전체 53곳의 공시 접근 결과는 `reachable` 8, `not_checked` 45이고, `archived`는 0이다. HTTP 200·응답 해시·과거 `archived` 표기만으로 원문 불변 보관을 증명하지 않는다. 정규화기는 보관 증거를 검증하는 도구가 아니므로 `archived`를 생성하지 않는다.

CI 원장 검사기는 기관 CSV의 `disclosure_status=archived`를 파일·행 번호·기관 ID와 함께 오류로 보고한다. `sources.csv`의 SHA-256은 응답 본문의 해시다. 원문 불변 보관을 확인하려면 `observations/` 기록을 통해 보관 객체와 해시를 대조해야 한다. [Audit 8 회귀 증거](../../docs/blueprint/audits/2026-11-28_registry_archived_without_bytes.md).

## 출처별 접근 결과 (이 환경, 2026-10-09)

| 출처 | 결과 | 비고 |
|---|---|---|
| www.klia.or.kr (생명보험협회) | 200 | 회원사 목록을 정적 HTML로 받음. 회원사변천과정(memberHis)은 JS로 채워져 파싱하지 못함 |
| pub.insure.or.kr (생보협회 공시실) | 200 | 경영공시 회사 목록 |
| www.knia.or.kr (손해보험협회) | 200, 간헐적 reset | 과제 지시문에는 403으로 적혀 있었다. 이번에는 첫 요청에서 connection reset이 나고 재시도에서 200을 받았다 |
| kpub.knia.or.kr (손보협회 공시실) | 200 | 정기경영공시 회사 목록 16곳 |
| www.kidi.or.kr (보험개발원) | 200 | 사이트링크 '보험회사 및 공제조합' |
| dart.fss.or.kr (DART) | 200 | 기업개황 업종 검색. 세션 쿠키가 없으면 302가 나서, 쿠키를 저장한 뒤 다시 요청했다 |
| www.fss.or.kr, fine.fss.or.kr, fisis.fss.or.kr | **서비스 중단 안내(200)** | FSS가 공지한 정전 점검으로 2026-10-08 18:00 ~ 10-10 24:00(KST) 동안 전체 대국민 서비스가 중단된다. **이번에는 감독당국 목록을 하나도 확보하지 못했다** |
| www.kdic.or.kr (예금보험공사, 부보금융회사 목록 후보) | connection reset | |
| www.data.go.kr | connection reset | 지시문과 같은 결과 |
| ko.wikipedia.org API | 429 rate limit | 3차 출처 시도였고 재시도하지 않았다. 사용하지 않음 |
| www.e-insmarket.or.kr (보험다모아) | 쿠키 없으면 302 루프, 쿠키 저장 시 200 | 회사 목록 페이지가 없어 사용하지 않음 |

회사 홈페이지 접근(`home_access`, 53곳 중 점검한 42곳, 나머지 11곳은 `not_checked`):

| 결과 | 곳 | 회사·비고 |
|---|---:|---|
| `reachable` | 20 | 200, 또는 JS·메타 리다이렉트를 한 번 따라간 뒤 200. 이 중 다수는 SPA라 정적 HTML에 공시 메뉴가 없다 |
| `js_shell` | 3 | 삼성생명, 미래에셋생명, KB라이프생명. KB라이프는 메타 리프레시 대상이 `https://http://notice.kblife.co.kr`로 깨져 있다 |
| `connection_reset` | 10 | KDB생명, DB생명, 신한라이프, 푸본현대생명, NH농협생명, 롯데손보, 삼성화재, NH농협손보, 예별손보, 마이브라운 |
| `geo_blocked` | 3 | ABL생명, 흥국생명(안내문의 차단 기간은 2026-10-07 ~ 10-26), IBK연금보험 |
| `empty_reply` | 2 | 하나생명, 하나손보 |
| `tls_error` | 3 | 한화생명(`ssl_legacy_renegotiation`), 동양생명(`tls_handshake_fail`), 현대해상(JS 리다이렉트 뒤 `tls_handshake_fail`) | <!-- vocab:allow -->
| `timeout` | 1 | iM라이프 |
| **점검 계** | **42** | |

- 지시문과 다른 결과: 삼성화재는 411이 아니라 connection reset이었다. DB손보는 KNIA·KIDI가 링크한 www.idbins.com이 200이었다. 지시문의 www.dbins.co.kr은 시도하지 않았다.

해외 IP 차단은 이 환경 탓만이 아니다. 운영 크롤러도 국내 IP에서 돌려야 할 가능성이 크다.

## 감독당국 교차검증 (2026-11-10)

**공백 1 해소.** 2026-10-09 서비스 중단 이후 예정된 감독당국(FSS/FISIS/파인) 교차검증을 2026-11-10에 수행했다. 두 목록의 정상 응답(200)과 기관별 대조를 [대조표](authority_crosscheck_2026-11-10.csv)에 연결했다. [Audit 7 검증 기록](../../docs/blueprint/audits/2026-11-19_registry_supervisory_crosscheck.md).

- FISIS 금융회사 목록: 생명보험(`PART_DIV=H`) 22행, 손해보험(`PART_DIV=I`) 34행. 기준년월 202606(FISIS 최신). `sources.csv`의 `fisis_20261110_*` 두 건.
- 파인 제도권 금융회사 조회: 국내생명 14, 외국생명 8, 국내손해 18, 외국손해 16으로 56행. 페이지별 조회 시각·URL·응답 sha256은 `sources.csv`의 `fine_20261110_*` 일곱 건.
- 두 목록은 55곳이 동일하고 서로 한 곳씩 다르다. FISIS에만 젠워스 모기지 인슈어런스 코퍼레이션 한국지점이, 파인에만 동경해상일동화재보험(주)서울지점이 있다.
- 합집합 57곳 중 `insurers.csv` 53곳은 모두 두 목록에 있다. 나머지 4곳은 MG손해보험·캐롯손해보험(두 목록에 있고 `excluded_or_historical.csv`에 기록), 동경해상일동화재보험(파인에만 있고 `excluded_or_historical.csv`의 DART 영문명 `AioiNissayDowaInsuranceCo.,Ltd.`와 같은 기관으로 추정), 젠워스(두 파일 모두에 없음)다.
- 대조표의 `comparison=excluded`는 2026-11-10 당시 `insurers.csv` 바깥 행과 대조했다는 뜻이다. 과거 판매본 범위는 `historical_product_scope`로 판정한다.
- `registry_table=insurers.csv`, `registry_id=insurer_id`로 조인한 보험사 53/53곳의 `listed_in`에 각 기관의 `fisis_source_id`를 반영했다. FISIS·파인·DART는 금융감독원 1곳에 해당하므로 한 번만 센다. 기존 KNIA 단일 출처 10곳을 포함해 53곳 모두 `two_or_more_sources`다. [Audit 8 원장 반영 증거](../../docs/blueprint/audits/2026-12-03_registry_fisis_recheck.md).
- `fisis_source_id`는 생명·손해보험 조회 1건, `fine_source_ids`는 해당 분류에서 조회한 전체 페이지를 세미콜론으로 연결한다. 파인 근거는 분류 단위이며 개별 기관의 페이지 번호는 미확인이라 `fine_source_ids`는 대조표에서 추적한다. 기관 ID가 비면 해당 사이트의 출처 참조도 비운다. 각 참조를 `sources.csv`의 URL·시각·응답 SHA-256과 `access_log.csv`의 정상 조회 기록으로 추적한다. `python3 -I tools/registry_check.py`가 이 연결과 53곳의 양쪽 목록 ID를 검사한다.
- 동경해상일동화재보험은 파인이 현행 외국손해보험회사로 조회하므로 현행 기관 편입 여부가 미확정이다. 젠워스는 FISIS에만 있으므로 기관 편입 근거를 따로 확인해야 한다(공백 10).
- 이 대조는 기관 목록에 한정된다. 상품·특약·판매본 목록이 아니며 당시 상품 목록은 53곳 모두 `unqueried`였다. `entity_evidence` 값은 당시 대조에서 다시 계산하지 않았다. 상품·특약·판매본 분모 열거는 T-DT-04의 실데이터 관문 D-04·O19를 따른다(공백 7). 이후에는 아래 초기 상품 목록 관측을 따른다. 회귀 검증은 `tools/tests/test_registry_authority_crosscheck.py`·`test_registry_crosscheck_note.py`에 있다([Audit 5 기록](../../docs/blueprint/audits/2026-11-10_registry_readme_sync.md)).

## 알려진 공백

2. **DART는 허가를 증명하지 않는다.** DART는 법인 등록 정보다. 업종 목록에는 국민생명, 리젠트화재, 그린손보, 한덕생명, 한일생명, 오렌지라이프 등 현행 협회 목록에 없는 회사와 펀드·보증기금이 섞여 있다. 1차 조사에서 DART에만 있던 이름은 `excluded_or_historical.csv`에 기록했다.
3. **KIDI 링크 목록은 일부 오래됐다.** DGB생명(현 iM라이프 표기와 매칭), MG손해보험, 캐롯손해보험이 들어 있다. MG손보와 캐롯은 KNIA 현행 목록에 없으며, 계약이전·합병 이력과 해당 승계 기관 ID를 과거 목록에 연결했다.
4. **판매중지 상품의 분모**는 과거 회사의 개인보험 판매본을 포함한다(ADR-0004·0018). 그린손보에서 MG손보를 거쳐 예별손보로, 캐롯에서 한화손보로, 한일생명에서 KB생명을 거쳐 KB라이프생명으로, 국민생명·한덕생명에서 미래에셋생명으로 이어지는 공시 탐색 경로를 기록했다. 각 판매본의 실제 공시 URL·상품 범위·문서 보존과 `review_required` 33곳의 기관 유형·과거 개인보험 판매 여부는 추가 확인이 필요하다.
5. **외국 재보험사와 기업보험 지점 8곳의 근거는 원래 KNIA 비회원 목록뿐이었다.** 2026-11-10 FISIS·파인 조회에서는 8곳 모두 기관으로 확인됐다. 다만 SCOR는 한글 정식명이 없고, 법인인지 지점인지도 대부분 추정이다. 재보험사는 개인 상품공시 대상이 아니라고 보고 공시실을 탐색하지 않았으며, 이 가정도 확인이 필요하다.
6. **영문명(`name_en`)은 대부분 비어 있다.** 출처에 영문 표기가 있는 경우(Munich Re, Hannover Re, SCOR, RGA)만 채웠다.
7. **공시실 URL 45곳이 비어 있다**(53곳 중 `archived` 0, `failed` 31, `blocked` 3, `unqueried` 19. `unqueried`는 접근 확인 후 보관 전 8곳과 미조회 11곳). SPA, 해외 IP 차단, 연결 거부가 원인이다. 국내 IP의 렌더링 브라우저나 XHR 분석이 필요하다. 국내 IP 수집 실행 환경은 T-DT-04의 열린 실데이터 관문 O19(결정 원장 §3)이다. 이 관문을 통과하기 전의 관측 결과는 09 P01·P02의 전체 상품·문서 분모와 확보율을 입증하지 않는다.
8. **계약이전과 합병 이력은 일부 확인했다.** 과거 목록에서 10건을 근거와 함께 연결했다. KLIA 회원사변천과정은 JS로 렌더링되고, KNIA에는 해당 페이지를 찾지 못했다.
9. **공제는 KIDI 링크 목록 한 곳에만 근거한다.** 군인공제회 등 KIDI에 없는 공제는 조사하지 않았다. 공제는 ADR-0018로 범위·확보율 분모에서 제외됐으므로 공제 상품공시 URL은 탐색하지 않는다. 정규화기가 유지하는 `product_list_status`와 사유 코드는 행의 조사 상태를 기록한다. 분모 편입은 `in_denominator`로 판단한다.
10. **KNIA 비회원사 목록 밖의 소형·신설 보험사가 더 있을 수 있다.** 2026-11-10 교차검증에서 FISIS에만 있는 젠워스 모기지 인슈어런스 코퍼레이션 한국지점과 파인에만 있는 동경해상일동화재보험(주)서울지점을 확인했다. 전자는 두 registry CSV 어디에도 없고, 후자는 `excluded_or_historical.csv`의 Aioi 영문명과 같은 기관으로 추정된다. 두 기관을 `insurers.csv` 분모에 넣을지는 편입 근거와 동경해상일동=Aioi 중복 여부를 확인한 뒤 결정한다.

## 초기 상품 목록 관측 (2026-11-19 KST)

`product_discovery.json`에는 재조회의 출처·조회 조건·시각·페이지·본문 SHA-256·종료 근거와 차단 구간이 있다. 두 협회와 회사 원장의 확인된 공시 진입점 8곳을 대상으로 R2 없이 공개 목록 메타데이터를 조회했다. 이번 감사의 수락 범위는 허용된 목록을 종료까지 읽고 나머지에 접근 증거를 남기는 것이다. [감사 수락 범위](../../docs/decisions/audit7-enumerate-products-first-source.md).

| 출처 | 관측 상품·특약 행 | ExpectedDocument 후보 | 범위·공백 |
|---|---:|---:|---|
| KLIA | 0 | 0 | robots.txt의 전체 금지로 비교공시 17개 조회 범위 차단 |
| KNIA | 0 | 0 | robots.txt HTTP 403으로 비교공시 19개 조회 범위 차단 |
| AIA생명 | 4,441 | 9,673 | 개인 판매·판매중지 및 별도 판매중지 특약 목록 |
| BNP파리바카디프생명 | 183 | 549 | 판매·판매중지 × 두 상품군. 파일·개별 판매본 참조 미확인 |
| 흥국화재 | 3,207 | 9,074 | 판매 장기·일반 전 페이지, 판매중지 장기 225쪽·일반 95쪽 |
| 에이스아메리칸(Chubb) | 3,391 | 10,173 | 판매·판매중지 목록. 판매중지 2,972행 |
| DB손해보험 | 0 | 0 | robots.txt의 공시 경로 금지 |
| 처브라이프생명·교보라이프플래닛·미쓰이스미토모 한국지점 | 0 | 0 | robots.txt 연결 오류로 목록 보류 |
| **합계** | **11,222** | **29,469** | 출처별 관측 행·문서 후보 수 |

`source_products`는 출처별 상품·특약·판매기간 표기를 보존한다. 동일한 이름의 서로 다른 기간·출처 ID를 구분하며, 행 키는 시스템 상품·판매본의 정규 식별자가 아니다. 명시적으로 식별한 단체보험·퇴직연금·자동차보험을 제외했다. 일반보험의 개인 여부·특약 연결·판매본은 후속 검증이 남아 있다. 우체국보험, 진입점 미확보 45곳, 별도 역사 목록은 이번 조사 대상 밖이다.

`expected_documents`는 `source_product_id`로 행에, `pages`로 해당 DiscoveryManifest 페이지에 연결한다. 문서 역할과 공개 참조를 기록하고, 참조가 없는 기대 문서는 `reference_unresolved`로 표시한다. 예를 들어 카디프의 상품 목록은 판매본 파일을 돌려주지 않아 문서 역할별 후보만 생성했다. 문서 요청 전이므로 모든 행은 `acquisition_status=unqueried`다. 전체 상품·특약·판매본 분모, 문서 확보율과 09 P01·P02의 완료는 별도 증거로 판정한다.

초기 실행과 회귀 시험은 [Audit 7 증거](../../docs/blueprint/audits/2026-11-18_enumerate_products_first_source.md)를 따른다.

## 재현

2026-10-09 기관 조사 원문 HTML은 저장소 밖(scratchpad의 `registry_raw/`)에만 있었다. 출처 판정은 `sources.csv`의 `retrieved_at` 기준이다. 초기 상품 목록의 관측 시각과 응답 해시는 별도 스냅샷에 있다. 나중에 같은 URL을 조회하면 응답과 해시가 달라질 수 있다.

```sh
python3 tools/enumerate_products.py --check
python3 -m unittest discover -s tools/tests -p test_product_discovery.py -v
```

수동 재조회는 `network_enabled=true`와 운영자 연락처를 포함한 crawler JSON 설정으로 실행한다. 출력 경로는 명시하며, 보존된 관측 스냅샷을 대체하기 전에 조회 상태와 행을 검토한다. 아래에서 `crawler.json`은 수동 실행용 설정 파일이다.

```sh
ONJEON_CRAWLER_ALLOW_NETWORK=1 python3 tools/enumerate_products.py --config crawler.json --snapshot product-discovery-new.json --max-pages 500
```

승인한 스냅샷을 `data/registry/product_discovery.json`에 옮긴 뒤 `python3 tools/enumerate_products.py --sync-registry`로 확인된 8곳의 `insurers.csv` 요약을 갱신한다. `--check`는 스냅샷 형식·출처·행 연결과 요약 일치를 로컬에서 검증한다.

## 소비: 기관 분모 적재 (T-DT-04)

`services/collect/src/adapters/registry.rs`가 이 디렉터리의 CSV를 읽어 기관 분모를 만든다(파일은 읽기 전용 입력이며 이 과제는 어떤 CSV도 수정하지 않는다). 범위 매핑:

- `insurers.csv` 53행 → 분모 기관(보험사). `public-epost`(우체국보험) → 분모 기관(공공기관으로 유형 구분).
- `coop-*`·`seed-coop-nh`(공제)·`public-ksure`(한국무역보험공사) → 분모에서 제외, 사유(`cooperative_out_of_scope`·`non_personal_lines`)와 출처(`data/registry/<파일>#<id>`)를 기록(ADR-0018 §4).
- `entity_evidence=seed` 행 → `seed_not_listed`로 제외(위 "seed는 분모에 넣지 않는다").
- `excluded_or_historical.csv` → V0 기관 분모에서 제외하고 `historical_or_non_insurer`로 기록한다. 과거 판매본의 상품 분모 편입 여부는 `historical_product_scope`로 따로 판단한다.

알 수 없는 어휘값은 기본값으로 처리하지 않고 적재를 실패시킨다(vocabulary 규칙 4). 적재된 분모는 `ProgressTable`의 기관 진행표로 만들어지고, 문서 종류별 확보·미확보(사유)는 `progress.rs`가 따로 센다.

## 전체 대상 추적 열 (정규화 후 추가)

| 열 | 축 | 뜻 |
|---|---|---|
| `entity_evidence` | `entity_evidence` | 기관 존재 근거. `seed`는 분모에 넣지 않는다 |
| `disclosure_access`, `home_access` | `host_access` | 이 환경에서의 접근 결과. 원문은 `*_detail` |
| `disclosure_status` | `acquisition_status` | 공시 원문 보관 상태. 접근 확인만으로 `archived`가 되지 않으며 현재 `failed`·`blocked`·`unqueried`만 있음 |
| `disclosure_gap_reason` | - | 보관 전 또는 접근하지 못한 이유. 기록된 공시실 접근 결과를 우선하며 `unqueried`의 접근 확인 후 보관 전·미조회를 구별 |
| `product_list_status` | `acquisition_status` | 기관 전체 상품·특약 목록의 확보 상태. 초기 목록의 부분 관측은 별도 사유로 기록 |
| `product_list_reason` | - | 전체 목록의 미확정 또는 미확보 사유. 초기 조회는 출처별 스냅샷에 연결한다 |
| `product_list_reason_codes` | - | 사유 코드(`;` 구분). 초기 조회분은 스냅샷에서 계산하며 미조회분은 정규화기가 계산 |
| `historical_product_scope`, `historical_scope_reason` | 과거·제외 목록 전용 | `in_scope`는 과거 개인보험 추적, `review_required`는 근거 확인 대기, `out_of_scope`는 근거 있는 제외. 범위 열이 없는 과거 CSV를 정규화하면 `review_required`로 시작 |
| `successor_insurer_id`, `successor_evidence_url` | 과거·제외 목록 전용 | 해당 이전·합병의 직접 승계 보험사 ID와 공고·공시 URL. 승계 ID는 현행 또는 과거 원장의 보험사 업종을 가리킨다. 판매 당시 보험사 ID, 실제 공시 위치, 상품별 판매본은 각각의 근거로 추적 |

| 사유 코드 | 붙는 행 | 뜻 |
|---|---|---|
| `awaiting_T-DT-04` | 일반 기관 CSV와 과거 `in_scope`의 `unqueried` | 이 기관의 상품·특약 목록은 아직 조회 전 |
| `awaiting_domestic_env` | 위와 동일 | 실데이터 열거는 국내 IP 수집 실행 환경(O19) 준비 전 |
| `disclosure_entry_missing` | 위 대상 중 `disclosure_url`이 없거나 `disclosure_access`가 `reachable`이 아닌 행 | 접근 가능한 공시 진입점을 확보하지 못함. 원문 보관 상태와 별개 |
| `foreign_sandbox_geo_blocked` | 위 대상 중 `home_access` 또는 `disclosure_access`가 `geo_blocked`인 행 | 해외 IP 샌드박스에서 해외 IP 차단 |
| `historical_scope_unverified` | 과거 `review_required` | 과거 개인보험 판매·보유계약 대상 여부 확인 대기 |
| `historical_out_of_scope` | 과거 `out_of_scope` | §7.1 범위 밖 기관이라 상품 목록 미조회 |
| `initial_discovery_partial` | 후보가 있는 4곳 | 기관 전체 목록은 미확정(`failed`) |
| `initial_discovery_failed` | 후보 없이 오류가 난 3곳 | `failed` |
| `initial_discovery_blocked` | 조회 범위가 모두 차단된 1곳 | `blocked` |

현재 `insurers.csv`는 `unqueried` 45곳, `failed` 7곳, `blocked` 1곳이다. `unqueried` 45행에 `disclosure_entry_missing`, 그중 3행에 `foreign_sandbox_geo_blocked`가 붙는다. 우체국보험도 `unqueried`이며 `disclosure_entry_missing`이 붙어 있다. 출처별 관측 성공은 초기 스냅샷의 manifest가 나타낸다. `tools/tests/test_registry_denominator.py`가 실제 CSV의 수치와 코드 규칙을 검사한다.

과거·제외 목록 49행도 공시와 상품 목록이 모두 `unqueried`다. T-DT-04는 `in_scope` 행의 과거 판매본을 열거하고, `review_required` 행은 확인할 공백으로 둔다. 범위 밖 6행에는 수집 대기 코드를 부여하지 않는다. `python3 -I tools/registry_check.py`가 이 구분과 사유, 승계 ID의 참조 무결성·비순환 경로 및 근거 URL 형식을 확인한다.

전 보험사·전 상품·전 특약이 확정 범위다(ADR-0004·0013). 설계 검증 표본(`docs/blueprint/validation/`)은 이 목록의 일부만 쓰지만 범위를 줄이는 것이 아니다. 이 표의 모든 행이 수집·처리될 때까지 상태와 사유를 갱신한다.

## 이 환경의 한계

조사는 해외 IP를 경유하는 샌드박스에서 했다. 해외 IP 차단(`geo_blocked`), 연결 끊김, JS 메뉴 때문에 확보하지 못한 공시 진입점이 많다. 운영 수집은 국내 경로에서 다시 확인해야 하며, 여기의 `failed`·`blocked`는 "보험사가 공개하지 않는다"는 뜻이 아니다(`not_disclosed`와 다름).
