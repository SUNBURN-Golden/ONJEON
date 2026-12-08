# Audit 9 결정 — 실제 빌드·리허설 환경 수락 기준

Decided by Claude (ONJEON autoloop, 2026-12-08); reversible.

**Decision:** 작업 계약에 실제 빌드 수락 기준을 넣는다. `T-WB-01`은 `npx next build`와 빌드 산출물의 `/coverage` 렌더링을, `T-MB-03`은 `flutter build apk --debug`를 수락 시험으로 가진다. `feature_registry`의 `web-*`·`entry-points`·`screen-states`도 같은 빌드를 수락 시험으로 등록한다. 같은 커밋의 두 빌드 산출물을 리허설 환경에 배포하고 스모크·롤백을 수행하는 `T-OP-11`을 신설한다. `T-OP-07`의 4주 리허설은 `T-OP-11`이 배포한 환경에서 수행하며, 배포 커밋과 웹·앱 산출물 해시를 기록한다. `tools/ci/check_build_evidence.py`와 CI `design-specs`가 이 요구를 정적으로 검사한다.

**Why:** Audit 9 finding은 계획의 수락 시험이 단위·위젯 시험에 머물러 `next build`·`flutter build`·배포가 어디에도 요구되지 않고, T-OP-07이 `docs/rehearsal/**`만 쓰는 합성 리허설이라는 점을 지적했다. 09의 제품 완료 증거와 BLUEPRINT §9.5는 실제 앱·공개 웹과 출시 경로를 요구하므로, 빌드·배포를 실행하지 않아도 계획상 통과할 수 있는 상태를 남길 수 없다.

**Options:** ['기존 과제의 시험 명령만 늘리고 환경 과제는 두지 않는다. 기각: 배포 수락 기준이 없다.', '운영 배포를 요구하는 과제를 추가한다. 기각: D-03(운영 환경)과 D-20(도메인·스토어 계정) 전 실행할 수 없고, 첫 출시 전에는 리허설 환경 배포로 충분하다.', '실제 빌드 수락 기준과 D-03으로 차단되는 리허설 환경 과제를 추가한다. 채택.']

**적용 및 검증.** `T-WB-01`·`T-MB-03`·`T-OP-07`·`T-OP-11`과 `feature_registry`를 갱신했다. `T-OP-11`은 D-03 시작 관문을 가지며, 공개 배포는 D-20 전 할 수 없다. [검사기](../../tools/ci/check_build_evidence.py)는 `BUILD-WEB`·`BUILD-MOBILE`·`DEPLOY-REHEARSAL` 규칙과 7개 변이 selftest를 가진다. [Audit 9 회귀 시험](../../tools/tests/test_audit9_real_build_evidence.py).

| 실행 | 결과 |
|---|---|
| `python3 -I tools/ci/check_build_evidence.py --selftest` | 위반 7개가 의도한 규칙으로 실패, 정상 1개 통과 |
| `python3 -I tools/ci/check_build_evidence.py` | 종료 0 |
| `python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py` | 기계 47/47 · 존재 72/72 |
| `python3 -m unittest discover -s tools/tests -v` | 1,923개 중 1,917개 통과, 6개 건너뜀 |
| `cargo test --all --locked --offline` | 종료 0 |

이 결정은 계획·수락 기준만 바꾼다. 실제 `next build`·`flutter build`·리허설 환경 배포를 실행하지 않았고, P01~P20 완료 증거를 대신하지 않는다. 실행 기록은 [Audit 9 증거](../../tools/evidence/audit9-plan-no-build-evidence/README.md)에 남겼다.

**Revisit if:** D-03이 특정 공급자·환경을 확정해 `T-OP-11`의 경로 권한이 달라지거나, 빌드 도구가 Next.js·Flutter가 아니게 되거나, 운영 배포를 별도 과제로 추가할 때.
