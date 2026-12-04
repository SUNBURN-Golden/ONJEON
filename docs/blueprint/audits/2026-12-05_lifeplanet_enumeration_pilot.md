# Audit 9 교보라이프플래닛 목록 열거 파일럿

`audit9-enumeration-pilot-path` · 2026-12-05 KST · BLUEPRINT L0/M3 · T-DT-07 → T-DT-04 · 09 P01·P02 개발 증거

T-DT-07은 교보라이프플래닛 판매 중·판매 중지 공시 HTML의 `outData.prdList` 배열을 읽고, 각 판매본에 약관·상품요약서·사업방법서의 기대 문서를 연결한다. T-DT-04는 `data/manifests/**`에 회차 기록을 쓸 수 있다. 목록의 종료 근거와 미탐색·차단은 탭별로 기록하며, 판매본별 문서 요청과 확보 상태는 별도 필드다. [실행 안내](../../../data/manifests/README.md) · [공유 스키마](../../../packages/schemas/README.md) · [작업 계약](../proposals/설계검토_결과/tasks.json)

2026-10-10 조사는 상품 목록 GET 두 건에서 판매 중 153행, 판매 중지 805행을 관측했다. 관측 기록에는 각 HTML의 URL·시각·SHA-256이 있고, HTML 사본의 보존 상태는 임시로 기록돼 있다. 이번 시험은 그 구조와 행 수를 합성 응답으로 재현했다. 실제 목록 조회는 O19 관문에 따른다. [조사 §3.5](../../research/2026-10-10_source_survey/C_life.md#35-교보라이프플래닛) · [요청 로그](../../research/2026-10-10_source_survey/requests/C_life.tsv#L40-L41) · [보존 상태](../../research/2026-10-10_source_survey/README.md#보존-상태)

| 합성 응답 | 목록 GET | 판매본 행 | 약관 | 상품요약서 | 사업방법서 | 원문 확보 |
|---|---:|---:|---:|---:|---:|---:|
| 판매 중 | 1 | 153 | 153 | 153 | 153 | 0 |
| 판매 중지 | 1 | 805 | 805 | 805 | 805 | 0 |
| 합계 | 2 | 958 | 958 | 958 | 958 | 0 |

총 기대 문서 2,874건을 저장한 파일을 다시 읽어 `fixture_only=true`와 문서별 결과를 대조했다. 모의 전송에는 robots GET 한 건도 있으며 문서 POST는 0건이다. 이름 변경·공용 문서·같은 행의 반복을 각각 보존한다. 정상 빈 배열은 종료 근거를 남긴다. 주석에만 있는 대입문과 이름이 바뀐 문서 필드는 구조 공백을 남기며, 명시적 빈 파일명은 해당 문서를 `not_found`로 기록한다. `Content-Length`보다 짧게 끝나는 HTTP 응답은 파싱 가능한 배열이 들어 있어도 목록 종료를 기록하지 않는다. 회귀에서 검사한 응답은 로컬 HTTP 서버가 보냈다. Python과 Rust의 계약 검사는 종료 근거가 빠진 완료 기록을 거부한다. [집중 회귀 시험](../../../tools/tests/test_lifeplanet_pilot.py) · [T-DT-07 과제 증거](../../release-readiness/evidence/T-DT-07/pilot-report.md)

짧은 합성 예시는 두 탭 3행·기대 문서 9건이며, CLI로 생성한 바이트를 회귀 시험에서 다시 대조한다. 상품 판매본 행 수는 공시 탭에 게시된 건수다. 합본 내부의 특약·별표, 가격 조건과 실제 원문 확보는 후속 검증 영역이다. P01·P02는 실제 분모·확보·화면 증거가 필요하다. [합성 manifest](../../../data/manifests/life-kyobo-lifeplanet/a75c595fbd7c0359f9f30e0a81ccde9ce1ed1bc2678f2ebfed1f86b748d7e56f.json) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md#1-수집관리-철저한-데이터-수집관리)

## 수정 1차 실행 결과

- 파일럿 시험 16개와 크롤러 시험 301개가 통과했다. 로컬 재생 결과를 저장소의 manifest와 바이트 단위로 대조했다.
- 전체 도구 Python 시험은 1,925개 중 1,919개 통과·6개 건너뜀이다. 공유 계약 코드 생성 검증 159개와 Rust·TypeScript·Dart 빌드 및 픽스처 왕복을 통과했다. [공유 계약 검증 로그](../../../packages/schemas/codegen/evidence/EVIDENCE.md)
- `ONJ_COMPAT_ALL_CLIENTS=1 cargo test --all --locked --offline`에서 Rust 시험 571개 통과, 1개 무시, 종료 코드 0을 확인했다.
- 설계 묶음은 기계 검사 47/47·존재 검사 72/72를 통과했다. 기관 원장·09 작업 링크·BLUEPRINT 수치 검사도 통과했다.
- 실행기 검증 84개, CI 검사기 21개, 별도 규칙 JSON 삽입 순서 시험 2개, 시나리오 API 시험 4개, 온톨로지 실행기 시험 4개가 통과했다.
- Compose 정적 검사 40개 통과, ShellCheck 부재로 1개 건너뜀. Docker Compose 부재로 실기동 검사는 미실행이다. docproc 호스트 시험 21개 통과, 지원 Poppler 버전이 필요한 시험 묶음 1개를 건너뛰었다.
- 출시 판정기는 등록된 T-DT-07 과제 증거를 읽을 수 있으며, P01·P02를 포함한 20개 목적 행이 미완료다.
