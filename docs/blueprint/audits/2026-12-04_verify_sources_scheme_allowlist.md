# Audit 5 출처 URL 스킴·호스트 제한

`audit5-verify-sources-scheme-allowlist` · BLUEPRINT §4 L0/L1 · P02/P03

시작 기준 `b448216c`에는 HTTPS와 정확한 등록 호스트 검사, 같은 출처 리다이렉트 제한이 있었다.
요청 명세에 따라 `detect`는 `data/registry/source_fetch_hosts.json`에 정확히 등록된 호스트의
HTTP와 HTTPS URL을 허용한다. 기본 포트인 HTTP 80과 HTTPS 443은 포트 생략과 같게 취급한다.
리다이렉트는 시작 URL과 스킴·호스트·포트가 같아야 한다. V1 표본 CSV 검증은 HTTPS를 요구하고,
HTTPS 다운로드는 TLS 인증서를 검증한다.

최초 URL은 작업 프로세스 시작 전과 작업 프로세스 안에서, 각 리다이렉트는 다음 요청 전,
최종 URL은 응답 본문 읽기 전에 검사한다. `file://`, `ftp://`, `data:`, 미등록 호스트와 잘못된
URL은 거부한다. URL 구문 오류를 만난 `detect`는 해당 출처를 `fetch_failed`로 보고한다.
`--archive-new`를 켜도 거부된 출처의 캐시·원본·관측을 쓰지 않는다. 로컬 보관소 재현은
`--raw file://…`를 지원한다.

## 로컬 회귀 증거

- 루프백 HTTP와 HTTPS에서 같은 출처의 두 리다이렉트를 거쳐 다운로드한 바이트가 캐시와
  임시 불변 보관소에 저장되고, 관측에 요청 URL과 최종 URL이 기록되는 것을 대조했다.
- 최초 요청, 작업 프로세스 직접 진입, 각 리다이렉트 코드와 최종 URL의 거부를 검증했다.
  HTTP의 다른 등록 호스트 리다이렉트에서 다음 요청·캐시·보관 생성이 없음을 확인했다.
  [출처 회귀 시험](../../../tools/tests/test_verify_sources_fetch.py).
- 기준판과 등록 호스트 검사 제거, 리다이렉트 출처 비교 제거, FTP 허용, HTTPS 전용 복구를
  메모리에서 시험했다. 다섯 경우 모두 단언 실패로 검출했다. 첫 기준판 변이 실행에는
  동기 opener 모의가 빠져 중단했고, 모의를 복구한 뒤 재실행했다.
  [변이 검증 스크립트](../../../tools/evidence/audit6-verify-sources-url-allowlist/check_mutations.py).

| 명령 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p 'test_verify_sources*.py' -v` | 71건 통과, 로컬 원본 보관소가 필요한 3건 건너뜀 |
| `python3 -m unittest discover -s tools/tests -v` | 1,900건 통과, 6건 건너뜀. `ONJEON_ONTOLOGY_RUNNER`에 로컬 빌드 실행기 지정 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84건 통과 |
| `python3 -I -m unittest discover -s tools/ci/tests` | 21건 통과 |
| `ONJEON_SMOKE_STATIC_ONLY=1 bash infra/compose/smoke.sh` | 40건 통과, 1건 건너뜀. Docker Compose 부재로 실제 기동 시험 생략 |
| `cargo test --all --locked --offline` | 568건 통과, 1건 제외 |
| 규칙 엔진 순서·시나리오 API·온톨로지 실행기의 `cargo test --locked --offline` | 각각 2건·4건·4건 통과 |
| 레지스트리·표본 메타데이터·어휘·설계 명세 검사 | 통과 |

이 기록은 [제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md) P02·P03의
로컬 도구 증거다. 실제 공시 확보율·R2 관측 대조·첫 출시 판정은 대응표의 완료 증거를 따른다.
