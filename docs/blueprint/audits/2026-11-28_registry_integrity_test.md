# Audit 8 기관 원장 무결성 검증

`audit8-registry-integrity-test`는 기관 원장을 검증하며 P01·P02에 연결된다. 시작 시점에 CI는 이미 `registry_check.py`를 실행해 CSV 행 폭, ID 중복, `listed_in`의 출처 참조, 정본 어휘의 상태 코드와 감독당국 대조를 검사했다. 같은 단계에 조사 회차별 건수와 접근 로그의 SHA-256 연결 검증을 추가했다. `entity_evidence=seed`는 `listed_in`이 비어 있어야 하고 분모(`in_denominator=true` 또는 ADR-0018 포함 대상)에 넣을 수 없다. 비시드 행의 `listed_in`은 검사기에 명시된 1차 HTTP 200 목록 출처 10건(KLIA·KNIA·KIDI·DART)을 중복 없이 참조할 수 있다. `insurers.csv`에만 2026-11-10 대조표에서 해당 보험사와 연결된 FISIS 목록을 추가로 요구한다. 메모 문구와 무관하게 탐색·이력·회사 페이지와 그 밖의 감독당국 출처는 제외한다. DART와 FISIS는 금융감독원 1곳으로 세며, 서로 다른 출처 기관 수가 `one_source`·`two_or_more_sources`와 일치해야 한다. [BLUEPRINT §6](../../BLUEPRINT.md#6-공유-어휘-enum-레지스트리) · [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

| 파일 | 2026-10-09 기관 조사 | 2026-11-10 감독당국 재조회 | 현재 데이터 행 |
|---|---:|---:|---:|
| `insurers.csv` | 53 | — | 53 |
| `cooperatives_and_others.csv` | 16 | — | 16 |
| `excluded_or_historical.csv` | 49 | — | 49 |
| `sources.csv` | 66 | 9 | 75 |
| `access_log.csv` | 98 | 14 | 112 |

출처와 요청 행은 각각 `retrieved_at`과 `attempted_at`의 날짜로 센다. 같은 총수라도 날짜별 배분이 달라지면 실패한다. 새 조사 회차를 이 원장에 추가할 경우 해당 회차 건수를 검사 기준과 함께 갱신한다.

## SHA-256 연결

`python3 -I tools/registry_check.py --access-digests`가 HTTP 200·`reachable`인 68건의 행 번호, 요청 시각, 목적, 요청·최종 URL, 해시 종류, 해시와 출처를 CSV로 출력한다. 최초 조사 49건의 응답 본문 해시는 `sources.csv`에서 읽고 요청 시각·URL, 출처 ID에 대응하는 접근 목적, `host`와 `final_url`을 대조한다. 회사 페이지 출처는 `sources.csv` `notes`의 `final_url=...` 리다이렉트 목적지(없으면 원래 요청 URL)와, 비회사 최초 조사 출처는 빈 `final_url`과 일치해야 한다. 같은 URL을 쓰는 DART 업종·페이지 조회는 기록된 목적의 파일명으로 구분한다.

재조회 14건의 해시는 당시 요청 기록에서 읽는다. 요청 기록 자체에 기대하는 `(method, url, post_data)` 14건이 중복·누락·미등록 항목 없이 각각 정확히 한 번씩 있어야 한다. 접근 결과를 선별하기 전에 요청 기록의 시각 날짜·호스트·최종 URL·HTTP 200·curl 종료 코드 0·요청 방식과 POST 인자, 그리고 그 요청에 명시된 `purpose`(출처 9건과 `sources.csv`에 없는 탐색·메타 요청 5건 모두)를 접근 로그와 대조한다. 출처 원장에도 있는 9건은 기대 `source_id`와 두 해시가 일치해야 하며, 비출처 요청 5건에는 `sources.csv` 행이 연결되지 않아야 한다. HTTP 200 출처나 재조회 요청에 대응하는 접근 행이 빠지거나 기록된 성공 결과·목적과 충돌하면 검사가 실패한다. [감독당국 요청 기록](../../../tools/evidence/audit5-registry-readme-sync/requests.tsv).

최초 조사 탐색 5건은 저장소에 당시 응답 본문이나 그 해시가 없어 `access_record_only`로 표시한다. 이 해시는 원래 CSV 행의 전체 필드를 키가 정렬된 공백 없는 UTF-8 JSON 객체로 직렬화해 계산한다. 검사기에 고정한 다음 다섯 기록이 모두 있어야 하며, 다른 요청에는 응답 해시가 필요하다. 응답 본문 해시는 정확히 63건이어야 하며, 접근 기록 해시를 응답 본문 해시로 사용하면 검사가 실패한다.

| `access_log.csv` 행 | 탐색 목적 |
|---:|---|
| 10 | DART 홈 |
| 14 | 한국화재보험협회 홈 |
| 15 | 금융위원회 홈 |
| 20 | 한국어 위키백과 홈 |
| 27 | DART 기업개황 검색 폼 첫 요청 |

이 검증은 저장소의 기관 조사 기록을 확인한다. P01·P02의 상품·특약·판매본 분모와 공시 원문 보존·확보율에는 별도 완료 증거가 필요하다.

## 로컬 확인

```sh
python3 -I tools/registry_check.py
python3 -I tools/registry_check.py --access-digests
python3 -m unittest discover -s tools/tests -p 'test_registry*.py' -v
```

기본 검사 결과는 `68 reachable HTTP 200 observations: 63 response body digests, 5 access record digests`다. 현재 원장의 해시 CSV는 수정 전후 바이트 단위로 일치했다. 회귀 시험은 CI의 명령(`Registry CSV references and access evidence` 단계)을 임시 원장에 실행해 폭·중복 ID·참조·상태 코드·건수·해시 연결 오류를 거부하고 입력을 보존하는지 확인한다. 해시 CSV를 원래 요청 기록과 전수 대조하고, 모호한 참조·잘못된 해시·재조회 기록 불일치도 검출한다. AIA 공시 행의 `final_url`을 원래 요청 URL로 바꾸거나 우체국보험(`public-epost`)의 `listed_in`을 비우고 `entity_evidence=seed`로 바꾸면 각각 `--access-digests`와 `--denominator`·기본 검사가 모두 실패한다. DART `6511`·`6512` 출처의 시각을 바꾸거나 FISIS 홈페이지의 `http_code`·`result`를 모두 `302`로 바꾸거나, 비출처 감독당국 요청 5건의 `purpose`를 오표기·교환(`probe:fisis_home.html` → `meta:fsv302_getPartDiv.json` 등)하거나, 파인 홈 탐색 행을 원래 시각을 유지한 채 FISIS 홈 탐색 복사본으로 두 입력 모두에서 치환해 행 수를 유지하거나, 탐색 페이지(`klia_home` 등)의 메모 문구를 고친 뒤 `public-epost.listed_in`에 연결해도 검사가 실패한다. [회귀 시험](../../../tools/tests/test_registry_check.py).

| 로컬 실행 | 결과 |
|---|---|
| 원장 회귀 시험 | 114개 통과 |
| `tools/tests` 전체 | 1,832개 통과, 6개 건너뜀 |
| 데몬 실행기 검증 | 81개 통과 |
| Rust 1.98.1 워크스페이스 | 566개 통과, 1개 제외 |
| 규칙 순서·시나리오 API·온톨로지 실행기 | 각각 2개·4개·4개 통과 |
| 워크플로·어휘·설계 명세·검증 자료·온톨로지 검사 | 통과 |
