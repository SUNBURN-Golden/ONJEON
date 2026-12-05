# Audit 9 교보라이프플래닛 목록 열거 파일럿

`audit9-enumeration-pilot-path` · 2026-12-05 KST · BLUEPRINT L0/M3 · T-DT-07 → T-DT-04 · 09 P01·P02 개발 증거

T-DT-07은 교보라이프플래닛 판매 중·판매 중지 공시 HTML의 `outData.prdList` 배열을 읽고, 각 판매본에 약관·상품요약서·사업방법서의 기대 문서를 연결한다. T-DT-04는 `data/manifests/**`에 회차 기록을 쓸 수 있다. 목록의 종료 근거와 미탐색·차단은 탭별로 기록하며, 판매본별 문서 요청과 확보 상태는 별도 필드다. [실행 안내](../../../data/manifests/README.md) · [공유 스키마](../../../packages/schemas/README.md) · [작업 계약](../proposals/설계검토_결과/tasks.json)

2026-10-10 조사는 상품 목록 GET 두 건에서 판매 중 153행, 판매 중지 805행을 관측했다. 관측 기록에는 각 HTML의 URL·시각·SHA-256이 있고, HTML 사본의 보존 상태는 임시로 기록돼 있다. 이번 시험은 그 구조와 행 수를 합성 응답으로 재현했다. 실제 목록 조회는 O19 관문에 따른다. [조사 §3.5](../../research/2026-10-10_source_survey/C_life.md#35-교보라이프플래닛) · [요청 로그](../../research/2026-10-10_source_survey/requests/C_life.tsv#L40-L41) · [보존 상태](../../research/2026-10-10_source_survey/README.md#보존-상태)

| 합성 응답 | 목록 GET | 판매본 행 | 약관 | 상품요약서 | 사업방법서 | 원문 확보 |
|---|---:|---:|---:|---:|---:|---:|
| 판매 중 | 1 | 153 | 153 | 153 | 153 | 0 |
| 판매 중지 | 1 | 805 | 805 | 805 | 805 | 0 |
| 합계 | 2 | 958 | 958 | 958 | 958 | 0 |

총 기대 문서 2,874건을 저장한 파일을 다시 읽어 `fixture_only=true`와 문서별 결과를 대조했다. 모의 전송에는 robots GET 한 건도 있으며 문서 POST는 0건이다. 이름 변경·공용 문서·같은 행의 반복을 각각 보존한다. 정상 빈 배열은 종료 근거를 남긴다. 주석에만 있는 대입문과 이름이 바뀐 문서 필드는 구조 공백을 남기며, 명시적 빈 파일명은 해당 문서를 `not_found`로 기록한다. `Content-Length`보다 짧게 끝나는 HTTP 응답은 파싱 가능한 배열이 들어 있어도 목록 종료를 기록하지 않는다. 회귀에서 검사한 응답은 로컬 HTTP 서버가 보냈다. Python과 Rust의 계약 검사는 종료 근거가 빠진 완료 기록을 거부한다. [집중 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py)

짧은 합성 예시는 두 탭 3행·기대 문서 9건이며, CLI로 생성한 바이트를 회귀 시험에서 다시 대조한다. 상품 판매본 행 수는 공시 탭에 게시된 건수다. 합본 내부의 특약·별표, 가격 조건과 실제 원문 확보는 후속 검증 영역이다. P01·P02는 실제 분모·확보·화면 증거가 필요하다. [합성 manifest](../../../data/manifests/life-kyobo-lifeplanet/a75c595fbd7c0359f9f30e0a81ccde9ce1ed1bc2678f2ebfed1f86b748d7e56f.json) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md#1-수집관리-철저한-데이터-수집관리)

## 수정 1차 실행 결과

- 파일럿 시험 16개와 크롤러 시험 301개가 통과했다. 로컬 재생 결과를 저장소의 manifest와 바이트 단위로 대조했다.
- 전체 도구 Python 시험은 1,925개 중 1,919개 통과·6개 건너뜀이다. 공유 계약 코드 생성 검증 159개와 Rust·TypeScript·Dart 빌드 및 픽스처 왕복을 통과했다. [공유 계약 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)
- `ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline`에서 Rust 시험 571개 통과, 1개 무시, 종료 코드 0을 확인했다.
- 설계 묶음은 기계 검사 47/47·존재 검사 72/72를 통과했다. 기관 원장·09 작업 링크·BLUEPRINT 수치 검사도 통과했다.
- 실행기 검증 84개, CI 검사기 21개, 별도 규칙 JSON 삽입 순서 시험 2개, 시나리오 API 시험 4개, 온톨로지 실행기 시험 4개가 통과했다.
- Compose 정적 검사 40개 통과, ShellCheck 부재로 1개 건너뜀. Docker Compose 부재로 실기동 검사는 미실행이다. docproc 호스트 시험 21개 통과, 지원 Poppler 버전이 필요한 시험 묶음 1개를 건너뛰었다.
- 출시 판정에서 P01·P02를 포함한 20개 목적 행이 미완료였다.

## 수정 2차 회귀 증거

- 모의 HTTP 200에서 앞 32 KiB 이후의 로그인 문구와 CP949 지역 차단 문구를 각각 재현했다. 배열이 함께 있어도 첫 탭은 `blocked`, 다음 탭은 `unqueried`로 기록되며 목록 GET은 첫 탭 한 건에서 멈춘다.
- `text/template`, `application/json`, VBScript, 외부 소스가 지정된 스크립트, 중첩 HTML 템플릿의 빈 배열은 구조 공백을 남긴다. 일반 JavaScript의 빈 배열은 행 수 0으로 종료된다. [파일럿 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py)
- Python 검증기와 Rust 검사기는 종료 행 수를 남겨 둔 채 행을 삭제하거나, 판매본에서 문서 역할을 누락·중복·교체하거나, 다른 판매본을 참조하는 문서를 넣거나, 조회 역할을 중복 선언한 기록을 각각 거부한다. 역할 순서를 바꾼 정상 fixture는 통과한다. [Python 계약 시험](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 계약 시험](../../../packages/schemas/src/tests.rs)
- 합성 응답 두 건에서 판매본 958행과 기대 문서 2,874건을 다시 확인했다. 로컬 재생 CLI는 추적 중인 3행·9건 예시와 같은 SHA-256 파일을 재사용했다. [합성 manifest](../../../data/manifests/life-kyobo-lifeplanet/a75c595fbd7c0359f9f30e0a81ccde9ce1ed1bc2678f2ebfed1f86b748d7e56f.json)
- 파일럿 18개, 크롤러 301개, 전체 도구 Python 1,921개가 통과했다. 전체 도구 모음에서 6개를 건너뛰었다. 계약 코드 생성과 증거 검증 160개, Rust·TypeScript·Dart 계약 빌드, Rust 작업 공간 시험 572개가 통과했다. Rust 시험 1개는 무시됐다. [갱신한 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 수정 3차 경로 검증

- T-DT-07의 합성 시험 증거를 이 보고서에 모았다. 회귀 시험에서 이 파일이 비어 있지 않고, T-DT-07의 허용·산출·충돌 경로에 등록됐음을 확인했다. 병합 기준점 `a432f9bd`와 비교한 변경 파일은 모두 Audit 9 노드의 허용 범위 안에 있다. [작업 계약](../proposals/설계검토_결과/tasks.json) · [경로 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py)
- 파일럿 시험 18개, 과제 증거 경로 시험 8개, 설계 묶음의 기계 검사 47개와 존재 검사 72개가 통과했다. 출시 판정은 목적 행 20개와 기능 64개가 미완료로 남았다.
- 전체 도구 Python 시험 1,921개가 통과했고 6개를 건너뛰었다. Rust 작업 공간 시험은 572개 통과, 1개 무시였다. 공유 계약 시험 160개와 Rust·TypeScript·Dart 계약 빌드가 통과했다. Docker Compose가 없어 Compose와 docproc는 호스트 시험만 실행했다. [공유 계약 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)

## 수정 4차 회귀 증거

- HTTP 200 응답의 `textarea`·`title`·`iframe` 등 텍스트 요소에만 목록 대입이 있으면 해당 탭에 `listing_assignment_missing` 공백을 기록한다. 같은 요소 뒤의 정상 스크립트는 처리하고 닫는 태그가 없는 스크립트는 종료 근거에서 제외한다. 실행 가능한 스크립트의 명시적 빈 배열은 그대로 행 수 0으로 검증된다. [파일럿 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py)
- Python과 Rust는 교보라이프플래닛 공시실 출처의 두 탭을 각 GET 요청에 대조한다. 누락·중복, 판매 중지 탭에 판매 중 URL을 붙인 경우, 잘못된 HTTP 메서드를 거부한다. 순서를 바꾼 두 탭과 정상 공백 기록은 통과한다. [Python 계약 시험](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 계약 시험](../../../packages/schemas/src/tests.rs)
- T-DT-07은 T-DT-04의 선행 작업이다. 출시 기능 `scope`·`denominator`·`collect`는 운영 과제의 상태와 출시 증거를 읽는다. 임시 합성 출시 기록을 쓴 회귀에서 파일럿 증거 없이 세 기능이 닫혔고, T-DT-04의 검토 증거를 지우자 세 기능이 다시 열렸다. 현재 출시 판정은 목적 행 20개와 기능 64개가 미완료다. [작업 계약](../proposals/설계검토_결과/tasks.json) · [출시 증거 경로 시험](../../../tools/tests/test_evidence_paths.py)
- 모의 목록 GET 두 건으로 판매본 958행과 기대 문서 2,874건을 재현했다. 로컬 재생 CLI는 추적 중인 3행·9건 예시와 같은 SHA-256 파일을 재사용했다. [합성 manifest](../../../data/manifests/life-kyobo-lifeplanet/a75c595fbd7c0359f9f30e0a81ccde9ce1ed1bc2678f2ebfed1f86b748d7e56f.json)
- 파일럿 19개, 크롤러 301개, 증거 경로 시험 8개가 통과했다. 전체 도구 Python 시험은 1,928개 중 1,922개 통과·6개 건너뜀이다. 코드 생성·증거 검증 161개와 Rust·TypeScript·Dart 계약 빌드를 통과했다. 이전 계약 릴리스 태그가 없어 호환 검사는 자체 시험과 합성 태그를 사용했다. [공유 계약 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)
- `ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline`에서 Rust 시험 573개가 통과하고 1개가 무시됐다. 내장 Python 코드 생성 시험까지 포함해 종료 코드 0을 확인했다. [형식·Clippy·작업 공간 검사](../../../packages/schemas/codegen/evidence/generic_checks.log)
- 설계 묶음은 기계 검사 47/47·존재 검사 72/72를 통과했다. 실행기 검증 84개, CI 검사기 21개, 규칙 JSON 순서 시험 2개, 시나리오 API 시험 4개와 온톨로지 실행기 시험 4개가 통과했다. Compose 정적 검사 41개 중 40개, docproc 호스트 시험 21개 중 20개가 통과했다. ShellCheck와 지정 Poppler 버전 부재로 각각 하나를 건너뛰었으며, Docker 부재로 컨테이너 시험은 미실행이다.

## 수정 5차 회귀 증거

- HTTP 200 응답에서 `if (false)`의 블록이나 단일 문장, 지연 실행 함수, 예외 발생 이후의 대입은 탭의 행 수를 확정할 수 없다. `nomodule`은 값이 없어도 적용되는 HTML 속성이다. 이 경우 해당 탭은 `listing_assignment_missing` 공백을 남기고 다른 탭이 정상이어도 회차의 `complete`는 `false`다. 일반 인라인 스크립트의 명시적 빈 배열과 합성 목록 958행·기대 문서 2,874건은 다시 검증했다. [파일럿 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py)
- Python과 Rust의 계약 검사는 교보라이프플래닛의 조회 역할을 약관·상품요약서·사업방법서로 고정한다. 완료 회차의 선언과 양쪽 탭의 모든 행에서 같은 역할을 지워도 두 검사는 기록을 거부한다. 세 역할의 순서는 자유롭다. [Python 계약 시험](../../../packages/schemas/codegen/tests/test_schemas.py) · [Rust 계약 시험](../../../packages/schemas/src/tests.rs)
- 파일럿 회귀 20개와 크롤러 회귀 301개가 통과했다. 로컬 재생은 추적 중인 3행·9건 예시와 같은 SHA-256 파일을 재사용했다. 전체 도구 Python 시험은 1,929개 중 1,923개가 통과하고 6개를 건너뛰었다. 공유 계약 검증 162개와 Rust·TypeScript·Dart 계약 빌드가 통과했다. [공유 계약 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)
- 내장 코드 생성 시험을 포함한 `ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline`은 574개 통과, 1개 무시로 끝났다. 별도 규칙 JSON 순서 시험 2개, 시나리오 API 시험 4개, 온톨로지 실행기 시험 4개와 설계 묶음 검사 47/47·72/72도 통과했다. Docker가 없어 Compose는 정적 검사만 실행했다.
