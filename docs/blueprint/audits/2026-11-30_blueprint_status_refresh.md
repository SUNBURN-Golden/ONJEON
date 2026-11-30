# Audit 8 — BLUEPRINT 구현 현황과 결정 대조

노드 `audit8-blueprint-status-refresh` · 기준 커밋 `c4a8c3d` · 대조일 2026-11-30 UTC.

| 항목 | 대조와 반영 |
|---|---|
| §6·§11 수치 | 시작 시점의 자동 생성 표를 Cargo 목록과 정본으로 재집계했다. 엔진 빌드 식별자 `0.2.0+snapshot-json-1`, 엔진 단위·통합 시험 277개, doctest 3개, 실제 조항 `fixture_only` 규칙 7건, 검증 자료 변조 시험 40개, 어휘 50축이 일치했다. 2026-10-09의 42건은 역사 기록이다. [수치 검사기](../../../tools/blueprint_counts.py) · [어휘 정본](../../../packages/schemas/vocabulary.json) |
| §4·§8·§9.2·§11 구현 범위 | Rust·TypeScript·Dart 계약 생성, 수집 어댑터·스풀·업로더, 공개·개인 로컬 Compose 분리, Flutter 프레임, 인프로세스 시나리오 계산 어댑터를 확인했다. 실제 릴리스 조회·HTTP·인증·기능 화면·공개 웹·사용자 이해 시험은 미완료다. [계약 생성](../../../packages/schemas/README.md) · [Compose](../../../infra/compose/README.md) · [수집 코드](../../../tools/crawler/) · [앱](../../../apps/mobile/README.md) · [API 어댑터](../../../services/scenario-api/README.md) |
| §9.3 DSL | rule-0.2의 일곱 기능은 현재 로더·평가기와 픽스처 회귀로 확인했다. 실제 상품군 적용은 M5·M6의 실제 사례·검수·릴리스 증거 및 해당 연산별 S6를 요구한다. [엔진 시험](../../../packages/rules-engine/tests/rule_02.rs) · [ADR-0020](../../decisions/ADR-0020-작업-단계와-V1-관문-정합화.md) · [DEC-O12](../../decisions/DEC-O12.md) |
| §12 결정 | O13 보관소 선택은 Cloudflare R2로 해결됐다. 원본 58키·파생 v2 61키와 바이트 대조는 2026-10-09 관측이다. O16의 앱 표시 허용 범위와 플래그·게이트 및 재배포 조건을 대조했다. §11 결정 인덱스를 다시 생성해 44개 ADR·DEC의 기존 해시를 확인했다. [결정 원장](../DECISIONS.md#3-결정-상태와-남은-차단-조건) · [ADR-0016](../../decisions/ADR-0016-원본-보관소-R2.md) · [DEC-D-12](../../decisions/DEC-D-12.md) |

## 로컬 실행 결과

### 초기 갱신

문서 변경 전 회귀 검사는 §4·§9의 API·화면 골격과 rule-0.2 상태, §12의 O13 행과 O16의 플래그 조건 누락을 검출했다. 변경 후 BLUEPRINT 회귀 82개가 통과했다. [구현 현황 회귀](../../../tools/tests/test_blueprint_current_state.py) · [결정 회귀](../../../tools/tests/test_blueprint_s12_sync_decisions.py).

| 명령 | 결과 |
|---|---|
| `python3 -I tools/blueprint_counts.py` · `python3 -I tools/blueprint_status.py` | 수치 표·ADR/DEC 대조 일치. 종료 0 |
| `python3 -m unittest discover -s tools/tests -v` | 1,840개 중 1,834개 통과. 원본·로컬 보관본과 구버전 SDK를 전제로 한 기존 시험 6개 건너뜀. 종료 0 |
| `ONJ_REQUIRE_RULE_02=1 cargo test --all --locked --offline` | 566개 통과, 기존 재생성 시험 1개 ignored. rule-0.2 회귀 44개와 공유 계약 효과 왕복 포함. 종료 0 |
| README의 순서 보존·시나리오 API·온톨로지 실행기 Cargo 시험 | 각 2개·4개·4개 통과. Rust 형식 검사와 Clippy도 통과 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과. 종료 0 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` · `ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 생성물 31개와 세 언어 빌드·픽스처 검사 통과. 앞선 `contracts-*` 태그가 없어 필드 삭제 자체 시험 통과 |
| `ONJ_COMPAT_ALL_CLIENTS=1 python3 -I -m unittest discover -s packages/schemas/codegen/tests -v` | 합성 태그 경로를 포함해 158개 통과. 종료 0 |
| `flutter analyze --no-pub` · `flutter test --no-pub` (`apps/mobile/`) | Flutter 3.47.7, 분석 및 시험 103개 통과. 종료 0 |
| `DOCPROC_REQUIRE_RUST_PARSER=1 python3 -B -m unittest discover -s services/docproc/tests -v` | Rust 근거 참조 파서 검증을 포함해 20개 통과, 호스트 Poppler 버전으로 추출 시험 클래스 1개 건너뜀. 종료 0 |
| `ONJEON_SMOKE_SKIP_STATIC=0 ONJEON_SMOKE_STATIC_ONLY=0 bash infra/compose/smoke.sh` | 작업 트리 전용 Docker 26.1.5·Compose 2.26.1에서 ShellCheck 0.10.0 포함 정적 시험 41개 통과. DB·객체 저장소의 양방향 격리, 원본 조건부 재쓰기 412 및 앱 쓰기·삭제 거부 403, 이전 볼륨 보존과 시험 자원 제거를 확인했다. `LIVE: PASSED`, 종료 0 |
| 기관 원장·어휘·검증 자료 검사, 온톨로지·설계 묶음·워크플로 검사와 데몬 dry run | 통과. 검증 자료 변조 40개를 의도한 사유로 검출 |
| `python3 -I tools/release_readiness/check.py --json` | P행 20개와 기능 64개가 모두 open. closed·excluded는 각각 0, 미완료로 종료 1 |

### 1차 보완

작업 프로세스 시작을 1초 늦추자 수정 전 시험에서 보고된 실패가 재현됐다. 1.5초 제한이 끝났을 때 요청 로그에는 첫 요청만 기록돼 있었다. 보완 후 루프백 시험은 첫 응답을 2초, 최종 헤더를 4초 늦추고 공통 제한으로 5초를 준다. 같은 시작 지연을 주입해도 두 요청 뒤 `deadline_exceeded`가 반환됐다. 프로세스의 공통 제한을 우회한 변이에서는 응답이 `changed`로 수락돼 이 회귀 시험이 실패했다. 정상 시험에서 다운로드와 보관 경로의 미생성도 확인했다. [루프백 HTTPS 회귀](../../../tools/tests/test_verify_sources_fetch.py).

| 재실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p test_verify_sources_fetch.py -v` | 34개 통과. 종료 0 |
| `CARGO_NET_OFFLINE=true python3 -m unittest discover -s tools/tests -v` | 1,840개 중 1,834개 통과, 기존 6개 건너뜀. 보고된 리다이렉트 시험 통과. 종료 0 |
| BLUEPRINT 회귀와 수치·결정 색인 검사 | 82개 통과. 수치와 ADR·DEC 44개 일치 |
| README의 Rust 시험, 형식 검사·Clippy와 데몬 실행기 시험 | Rust 작업 공간 566개 통과, 기존 1개 ignored. 순서 보존·시나리오 API·온톨로지 실행기 각각 2개·4개·4개 통과. 데몬 실행기 81개 통과 |
| 계약 생성·호환성, Flutter, 문서 복원 호스트 시험 | 계약 시험 158개 및 세 언어 빌드·일치 검사 통과. Flutter 분석·시험 103개 통과. 문서 복원 20개 통과, 호스트 Poppler에 따른 기존 건너뜀 1개 |
| `bash infra/compose/smoke.sh` (로컬 실제 기동) | 첫 실행은 외부 하네스의 165초 제한에 종료 중 도달했다. 하네스 제한을 300초로 늘려 재실행한 결과 정적 시험 41개와 실제 영역·권한·보존·정리 검사를 통과했다. `LIVE: PASSED`, 종료 0 |

이 갱신의 증거는 문서·로컬 구현 대조에 해당한다. 첫 출시 판정은 실제 수집·디지털 트윈·소비자 화면의 완료 증거와 T-OP-08을 따른다. [09_제품목적_대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
