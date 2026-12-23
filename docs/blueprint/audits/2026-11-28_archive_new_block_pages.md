# Audit 8 HTTP 200 차단 응답의 원문 보관 방지

`audit8-archive-new-block-pages`는 Blueprint A1·Q7·L1과 제품 목적 대응표 P02·P03의 원문 보존에 연결된다. `sources.csv`에는 ABL생명·흥국생명·IBK연금보험의 해외 접속 차단 응답과 금융감독원 서비스 중단 응답이 HTTP 200으로 기록되어 있다. [기관 원장 조사 기록](../../../data/registry/README.md#출처별-접근-결과-이-환경-2026-10-09).

작업 시작점 `3cb1b52`의 `detect`는 이미 표본 형식별 MIME, PDF 시그니처 및 일부 HTML 차단 문구를 검사했다. 같은 코드에 로컬 응답 픽스처를 넣어 EUC-KR 해외 접속 차단 안내, HTML MIME으로 표시된 XML 오류, 충돌하는 `Content-Type` 헤더, 문구로 식별할 수 없는 일반 안내 HTML이 모두 다운로드 검사를 통과하는 것을 재현했다. 해외 접속 차단 안내의 해시를 기준으로 둔 `detect --archive-new` 경로는 `unchanged_bytes`를 반환하고 안내문을 원본 객체와 관측으로 보관했다.

다운로드 작업 프로세스는 단일 RFC 9110 `Content-Type` 헤더(중복 헤더, 단일 헤더 내 쉼표로 결합된 충돌 미디어 타입, 잘못된·충돌하는 매개변수 거부)를 표본의 기대 형식과 맞춘다. PDF는 버전 헤더·`startxref`/`%%EOF`·교차 참조 표 또는 PDF 1.5+ 교차 참조 스트림·PDF 1.2+ 이름 이스케이프(`#XX`)를 디코딩한 `/Root` 카탈로그(압축 `/ObjStm` 복호화 포함)·`/Pages` 트리와 도달 가능한 `/Page` 객체를 검증해 헤더만 있거나 `%%EOF`만 붙이거나 압축 카탈로그가 손상된 무효 문서를 거부한다. `application/xhtml+xml`은 전체 본문의 XML 정형성과 `{http://www.w3.org/1999/xhtml}html` 루트 요소(내부 `<!ENTITY>` 거부)를 요구하고, `text/html`은 선행 HTML 마크업과 비HTML XML 네임스페이스 거부를 검사한다. HTML 바이트의 SHA-256을 원장의 `200_geoblock_notice`·`200_service_outage_notice`에 대조하고, 앞 256 KiB를 증분 디코더로 디코딩해 창 경계에서 멀티바이트 문자(EUC-KR·UTF-8)가 잘려도 앞부분 문구가 깨지지 않게 한국어·영어 지역 제한(`해외 IP에서는 접속이 제한됩니다` 등) 및 서비스 중단 문구를 검사한다. `<title>`은 본문 주 내용과 분리해 별도로 검사하므로 정상 `<title>`이 있더라도 본문 유일 텍스트가 버튼·링크·옵션·`<nav>`·`<footer>` 안에 있으면 누락 없이 검사하며, 명시적 지역 제한 단정 문구는 본문 전체 텍스트에서도 검사한다. 본문 주 내용이 있을 때는 링크(`<a>`)·버튼·옵션·`<nav>`·`<footer>` 안의 짧은 안내 라벨(`서비스 중단 안내`, `서비스 점검`, `해외 IP 차단 안내`)을 제외해 정상 공시를 거부하지 않는다. 원장 읽기나 필수 열 확인이 실패하면 HTML 수집을 실패 처리한다. 거부 응답은 `fetch_failed`와 상세 사유로 보고되고 종료 코드 1에 반영된다. 이 검사는 캐시 저장, 현재 표본 해시 비교, `--archive-new`의 원본 및 관측 기록 생성보다 앞선다. [검증 코드](../../../tools/verify_sources.py).

## 로컬 회귀 증거

- 루프백 HTTPS의 실제 `detect --archive-new` 경로에서 실제 유효한 PDF(카탈로그·페이지·교차 참조와 `/Cata#6Cog` 이스케이프 포함), 정상 HTML·XHTML, 보험료 표와 `서비스 중단 안내` 바닥글 링크가 있는 정상 공시 HTML을 보관했다. 지역 차단(`해외 IP에서는 접속이 제한됩니다`가 본문 문단 또는 정상 `<title>`과 함께 HTML/XHTML `<button>`에 들어간 응답과 창 경계에서 EUC-KR 멀티바이트가 잘린 응답 포함)·WAF·누락/중복/단일 헤더 쉼표 충돌 MIME·헤더만 있는 PDF·압축 카탈로그 또는 `/ObjStm` 스트림이 손상된 PDF 1.5·비HTML XML(`application/xhtml+xml`의 `<body xmlns="urn:example:status">`)·위장 HTML 및 PDF는 `fetch_failed`로 보고됐고 기존 캐시와 보관 파일의 바이트가 일치했다.
- 두 원장 상태에 문구로 식별할 수 없는 합성 HTTP 200 안내문의 실제 SHA-256을 각각 등록했다. 기준 해시까지 안내문과 일치해도 차단됐으며 이전 정상 보관 객체와 관측 JSON이 보존됐다. 같은 원장에 상태 `200`으로 등록한 정상 HTML은 정상 보관됐다.
- 저장소의 `sources.csv`에 기록된 해외 차단 3건과 서비스 중단 3건의 해시를 모의 응답 해시로 넣어 실제 원장 조회가 6건 모두를 식별하는 것을 확인했다.
- 단위 시험은 유효 PDF 변형(PDF 1.7·`/Cata#6Cog` 등 PDF 1.2+ 이름 이스케이프·PDF 1.5 교차 참조 스트림과 압축 `/ObjStm` 필터 변형·증분 갱신·크롤러 픽스처 및 `pdftotext` 종료 코드 0 대조), 손상된 압축 카탈로그·`/Pages`·무효 이름 이스케이프 거부, 유효·무효 XHTML 및 `text/html` 마크업, 단일 헤더 충돌·정상 RFC 9110 `Content-Type` 매개변수, 64 KiB·256 KiB 창 경계의 EUC-KR/UTF-8 멀티바이트 분할, 기존 WAF·로그인·지역 제한(정상 `<title>` + HTML/XHTML 버튼/링크/바닥글 포함)·중단 검사, 정상 공시의 버튼·바닥글·내비게이션 링크와 해외 관련 문구, 원장 누락·열 오류를 확인했다. [회귀 시험](../../../tools/tests/test_verify_sources_fetch.py).

| 실행 명령 | 로컬 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_verify_sources*.py' -v` | 80개 통과, 로컬 원본 보관본 필요 시험 3개 건너뜀 |
| `python3 -m unittest discover -s tools/tests -v` | 1,902개 통과, 원본 보관본 필요 시험 5개와 구버전 botocore 대상 시험 1개 건너뜀 |
| `python3 -I -m unittest discover -s tools/ci/tests -v` | 21개 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `cargo test --all --locked --offline` | 568개 통과, 1개 제외 |
| 별도 Cargo 매니페스트의 `cargo test --locked --offline` | 엔진 해시 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개 통과 |

문구 검사의 범위는 HTML 본문 앞 256 KiB의 알려진 패턴이다. 원장 해시 비교와 `application/xhtml+xml` 정형성 검사는 전체 본문 바이트에 적용된다. 실행에는 루프백 응답과 임시 로컬 보관소를 사용했다. P02·P03의 실제 공시 확보와 R2 관측 대조는 [제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)의 완료 증거를 따른다.
