# 공시 목록 열거 기록

T-DT-07은 교보라이프플래닛 공시실의 판매 중·판매 중지 탭에 있는 판매본을 열거한다. 탭마다 기간 필터 없이 내장 배열을 한 번 읽는다. 각 판매본에 약관·상품요약서·사업방법서의 기대 문서를 기록한다. [발견 스키마](../../packages/schemas/json/discovery_manifest.schema.json) · [기대 문서 스키마](../../packages/schemas/json/expected_document.schema.json)

## 로컬 재생

저장소 루트에서 실행한다. 입력은 합성 HTML 두 개다.

```sh
python3 -m tools.crawler.lifeplanet_pilot replay \
  --on-sale tools/tests/fixtures/lifeplanet/on-sale.html \
  --discontinued tools/tests/fixtures/lifeplanet/discontinued.html
python3 -m unittest discover -s tools/tests -p test_lifeplanet_pilot.py -v
```

출력은 `data/manifests/life-kyobo-lifeplanet/<SHA-256>.json`에 회차당 한 파일이다. 같은 입력의 재생은 같은 파일을 사용한다. 명령은 두 탭을 끝까지 검증하면 0, 공백 기록을 포함한 회차를 저장하면 1, 실행·쓰기 오류 시 2를 반환한다. [저장된 합성 예시](life-kyobo-lifeplanet/a75c595fbd7c0359f9f30e0a81ccde9ce1ed1bc2678f2ebfed1f86b748d7e56f.json)

## 읽는 법

- 탭마다 `termination`과 `gap` 중 하나를 기록한다. `complete=true`는 두 탭의 배열 끝을 확인했다는 뜻이다. 파서는 닫는 태그까지 읽은 인라인 JavaScript에서 주석·빈 문장·정적 문자열을 건너뛴 직후의 `var result` 대입을 확인한다. 그 대입이 명시적인 빈 배열을 담으면 `termination.row_count=0`으로 기록한다. 목록 대입을 조건문·함수 안이나 `nomodule` 스크립트, 템플릿 등에서만 발견하면 탭별 `gap`을 남긴다. HTTP 응답이 잘리거나 행에 기대 문서 필드가 빠진 경우에도 공백을 기록한다. 응답 어디에서든 알려진 접근 차단 문구를 발견하면 배열이 있어도 차단으로 기록하며 이후 실제 조회를 멈춘다.
- `source_row_number`는 입력 배열에서 1부터 시작한다. 행 식별자는 출처·탭·원상품 코드·이름·판매기간 등과 같은 행의 발생 순서를 반영한다. 동일한 상품명·기간이나 같은 문서 파일을 공유하는 행도 유지한다. 표에 게시된 판매기간이 `99991231`로 끝나면 `sale_end=null`로 저장한다.
- `document_request`는 목록에 게시된 다운로드 호출 정보다. 발견 시 확보 상태는 `unqueried`다. 조회한 목록의 파일명 공백은 `not_found`, 목록 안의 잘못된 참조는 `failed`로 남는다. 세 경우 모두 기대 문서 분모에 남는다. 확보 판정에는 원본 보존·구획 추출·승인된 판 연결이 필요하다.
- 공유 계약 검사는 판매 중·판매 중지 탭이 해당 GET 요청과 함께 정확히 한 번씩 기록됐는지 확인하고, 종료 행 수를 저장된 행 수와 대조한다. 교보라이프플래닛의 `queried_doc_roles`에는 약관·상품요약서·사업방법서가 각각 한 번씩 있어야 한다. 각 판매본은 역할마다 기대 문서 하나를 가지며 각 문서의 `listing_row_id`는 해당 판매본과 일치해야 한다.
- `replay` 출력은 항상 `fixture_only=true`다. 판매본 행·기대 문서 수는 해당 탭과 지원 문서 역할에 한정된다. 문서 안에 합본된 특약·별표와 가격 조건은 별도 확인이 필요하다. 제품 증거 기준은 [09 P01·P02](../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md#1-수집관리-철저한-데이터-수집관리)를 따른다.

## 실제 조회

T-DT-04의 O19 국내 IP 관문 통과 후 승인된 환경에서만 수동 실행한다. 기존 크롤러 설정 파일에 운영 연락처와 `network_enabled=true`가 있어야 한다.

```sh
ONJEON_CRAWLER_ALLOW_NETWORK=1 python3 -m tools.crawler.lifeplanet_pilot live \
  --o19-approved --crawler-config /path/to/crawler.json
```

robots 확인 요청과 목록 GET 두 건에 한해 호스트 간격·응답 크기·요청 상한을 적용한다. 문서 POST 호출은 manifest의 참조로만 기록한다. [BLUEPRINT §12](../../docs/BLUEPRINT.md#122-아직-결정되지-않은-사항) · [Audit 9 시험 기록](../../docs/blueprint/audits/2026-12-05_lifeplanet_enumeration_pilot.md)
