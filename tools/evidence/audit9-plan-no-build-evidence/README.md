# Audit 9 실제 빌드·리허설 환경 수락 기준

노드 `audit9-plan-no-build-evidence` · 기준 `63ff3e32` · 2026-12-08

## 발견

작업 계약의 수락 시험이 단위·위젯 시험에 머물러 있었다. `tasks.json`에 `next build`·`flutter build`·배포 명령이 하나도 없었고, `web-coverage`의 수락 시험은 `cargo test -p onjeon-api coverage_status`와 `python3 -I tools/ci/check_i17.py`뿐이었다. T-OP-07은 `docs/rehearsal/**`만 쓰는 합성 리허설이었다.

| 기준판 확인 | 결과 |
|---|---|
| `git show 63ff3e32:.../tasks.json \| grep -c 'next build'` | 0 |
| `git show 63ff3e32:.../tasks.json \| grep -c 'flutter build'` | 0 |
| `git show 63ff3e32:.../tasks.json \| grep -c 'deploy'` | 0 |
| `git show 63ff3e32:.../tasks.json \| grep -c 'T-OP-11'` | 0 |
| T-OP-07 `tests` | `시험 (운영 기록)` |
| T-OP-07 `prereq_tasks` | 실제 빌드·배포 환경 과제 없음 |

## 수정

| 위치 | 수정 |
|---|---|
| T-WB-01 | `cd apps/web && npx next build`와 `npm test -- coverage`를 수락 시험에 추가하고, 완료 기준에 실제 빌드 산출물과 빌드 산출물의 `/coverage` 렌더링을 요구했다. Next.js 설정·잠금 파일 경로를 허용 경로에 추가했다 |
| T-MB-03 | `cd apps/mobile && flutter build apk --debug`를 추가하고, 완료 기준에 실제 앱 번들을 요구했다 |
| `feature_registry` | `web-static`·`web-coverage`·`web-releases`·`web-legal`의 수락 시험에 `npx next build`, `entry-points`·`screen-states`에 `flutter build`, `rehearsal`에 배포·검증 명령을 등록했다. 증거 문구도 실제 빌드 산출물 기준으로 고쳤다 |
| T-OP-11 (신설) | 같은 커밋의 `next build`·`flutter build` 산출물을 리허설 환경에 배포하고 `/`·`/coverage`·앱 진입점 스모크와 롤백을 수행한다. `allowed_paths`/`produces`는 `infra/rehearsal/**`, `tools/rehearsal/**`, 자기 증거 경로다. D-03 시작 관문을 둔다 |
| T-OP-07 | T-OP-11을 선행으로 추가하고 `tools/rehearsal/**`·`infra/rehearsal/**`를 입력으로 받는다. 4주 리허설은 T-OP-11이 배포한 실제 환경에서 수행하며, 배포 커밋·산출물 해시를 기록해야 한다 |
| `tools/ci/check_build_evidence.py` | 위 수락 기준을 정적으로 검사한다. `BUILD-WEB`·`BUILD-MOBILE`·`DEPLOY-REHEARSAL` 규칙과 7개 변이 selftest, 1개 정상 사례가 있다 |
| CI | `design-specs` 작업이 `check_build_evidence.py --selftest`와 본 검사를 실행한다 |

## 검증

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_build_evidence.py --selftest` | 위반 7개가 각각 의도한 규칙으로 실패, 정상 1개 통과, 종료 0 |
| `python3 -I tools/ci/check_build_evidence.py` | `real builds and a rehearsal deploy are required`, 종료 0 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 47/47 · 존재 72/72 통과, 종료 0 |
| `python3 -I tools/ci/check_bootstrap.py --strict-paths` | G1/G2/G31 위반·사용 불가 시험 경로 0, 종료 0 |
| `python3 -I tools/ci/check_product_purpose.py` | P01~P20 연결·소유자·필수 시험 ID 통과, 종료 0 |
| `python3 -I tools/decision_status.py` | 결정 색인·표 동기화, 종료 0 |
| `python3 -m unittest discover -s tools/tests -v` | 1,925개 실행, 6개 건너뜀, 실패·오류 0 |
| `python3 -m unittest discover -s tools/ci/tests -v` | 25개 통과 |
| `python3 -m unittest tools.tests.test_daemon_dry_run -v` | 326개 통과 |
| `cargo test --all --locked --offline` | 종료 0 |
| 규칙 순서·시나리오 API·온톨로지 실행기 시험 | 각각 2·4·4개 통과 |

추가 회귀는 [Audit 9 시험](../../tests/test_audit9_real_build_evidence.py)과 [CI 검사기 시험](../../ci/tests/test_ci_checkers.py)에 있다. 가역 결정 기록은 [audit9-plan-no-build-evidence](../../../docs/decisions/audit9-plan-no-build-evidence.md)다. 데몬 시험 파일을 고쳤으므로 `tools/daemon/reports/`의 소스 해시 머리말과 시험 로그를 다시 만들었다.

수정 라운드 1(리뷰 `st_build_review`): `03_작업명세.md` §3 표에서 빈 줄과 한 줄에 붙어 있던 `Audit 9`·`제품 목적 대응표(09) 연결` 행을 분리했고, T-WB-01 명세 행의 경로 목록에 `apps/web/next-env.d.ts`를 추가해 `tasks.json`과 맞췄다. 두 회귀를 `SpecDocument` 시험 2개로 고정했고, 전체 `tools/tests` 1,925개를 다시 실행해 통과했다.

## 보증하지 않는 것

- 이 노드는 **계획·수락 기준**을 고친다. 실제 `npx next build`, `flutter build`, 리허설 환경 배포를 실행하지 않았다. 실행 증거는 T-WB-01·T-MB-03·T-OP-11의 몫이다.
- `apps/web`는 아직 저장소에 없고, `apps/mobile`에는 플랫폼 폴더가 없다. 실제 빌드는 해당 과제가 만든다.
- T-OP-11은 D-03(운영 환경) 전 시작할 수 없고, 공개 배포는 D-20(도메인·스토어 계정) 전 할 수 없다. 이 계획은 첫 출시 완료 증거가 아니다.
- `P01~P20` 행은 여전히 열려 있다. 정적 검사 통과는 제품 완료가 아니다.
