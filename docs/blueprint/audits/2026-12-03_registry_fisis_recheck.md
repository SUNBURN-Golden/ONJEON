# Audit 8 감독당국 교차검증의 기관 원장 반영

`audit8-registry-fisis-recheck` · 2026-12-03 KST · BLUEPRINT L0/V0 · 09 P01

2026-10-09 금융감독원 서비스 중단 뒤 미뤄 둔 조회는 2026-11-10에 성공했다. FISIS 기준년월 `202606`의 생명·손해보험 목록 56행과 파인 제도권 금융회사 목록 56행을 대조한 결과, 양쪽에서 `insurers.csv`의 보험사 53곳이 모두 확인됐다. 기관별 ID와 조회 URL·시각·응답 SHA-256은 기존 조회 기록에 있다. [기관별 대조표](../../../data/registry/authority_crosscheck_2026-11-10.csv) · [Audit 7 검증](2026-11-19_registry_supervisory_crosscheck.md) · [2026-11-10 요청 기록](../../../tools/evidence/audit5-registry-readme-sync/requests.tsv).

이번 감사에서는 대조표의 `registry_id`를 `insurer_id`로 조인하고, 해당 업권의 `fisis_source_id`를 각 보험사의 `listed_in`에 추가했다. 파인은 기관 ID를 대조하는 데 사용했고 페이지 번호가 확인되지 않아 분류별 페이지 참조를 대조표에 남겼다. 발행 기관 수를 계산할 때 FISIS·파인·DART는 금융감독원 1곳이다. KNIA 단일 출처였던 10곳(원수 손보사 4곳·재보험사 6곳)을 포함해 `two_or_more_sources`가 43곳에서 53곳으로 늘었다. 기존 목록 출처와 관측 시각은 보존했다. [기관 원장](../../../data/registry/insurers.csv) · [금융감독원 DART](https://dart.fss.or.kr/guide/main.jsp?menu=300).

2026-12-03 UTC 00:04:57에 FISIS 생명보험 목록 POST, 00:05:07에 파인 국내생명보험 1쪽 GET을 다시 시도했다. 두 요청 모두 TLS 연결이 HTTP 응답 전에 종료됐다(curl 56, HTTP 코드 000, 수신 0바이트). 원장에 반영한 정상 조회의 기준일은 2026-11-10이다.

ADR-0018의 기관 분모는 보험사 53곳과 우체국보험 1곳이다. 젠워스와 동경해상일동화재보험의 편입 근거는 원장 README의 공백 10에서 추적한다. 상품·특약·판매본 및 문서 분모와 실제 확보율은 09 P01·P02의 완료 조건이다. [기관 원장 README](../../../data/registry/README.md) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

## 검증

- `python3 -I tools/registry_check.py`가 원장의 FISIS 참조·대조표·조회 기록을 검증하고 발행 기관 기준으로 근거 등급을 검산한다. 새 회귀 시험 3개를 수정 전 검사기에 실행했을 때 누락·잘못된 출처, 갱신되지 않은 등급, DART와 FISIS를 별개 기관으로 센 경우를 검출하지 못해 6개 사례가 실패했다. 수정 후 원장 회귀 시험 100개가 통과했다. CI와 같은 명령도 임시 원장에서 FISIS 참조 누락과 갱신 전 등급을 거부했다. [검사기 시험](../../../tools/tests/test_registry_check.py) · [조회 증거 시험](../../../tools/tests/test_registry_authority_crosscheck.py).
- `python3 -I tools/registry_check.py --denominator`의 54개 기관 ID를 대조했다. 이전 원장과 셀을 비교해 보험사 행의 `listed_in`과 `entity_evidence`에만 차이가 있음을 확인했다. 대조표, 출처·접근 기록 및 기타·제외 원장 CSV는 바이트 단위로 일치했다.
- `python3 -m unittest discover -s tools/tests -v`는 1,902개 중 1,896개 통과, 기존 건너뜀 6개였다. 실행기 검증 84개와 CI 검사기 21개도 통과했다.
- `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline`는 568개 통과, 기존 무시 1개였다. 별도 JSON 삽입 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개도 통과했다. 어휘·BLUEPRINT·09 대응 검사, 표본 변이 40개, Rust 포맷·Clippy 검사도 통과했다.
- Compose 스모크의 정적 단계는 40개 통과, ShellCheck 미설치로 1개 건너뜀이다. 실기동 단계는 Docker Compose가 설치되어 있지 않아 실행할 수 없었다.
