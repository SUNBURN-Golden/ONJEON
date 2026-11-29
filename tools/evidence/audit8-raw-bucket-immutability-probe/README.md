# Audit 8 로컬 원본 버킷 덮어쓰기 검증

기존 SeaweedFS 신원 파일은 `public-zone`에 원본 버킷의 `Write`를 허용했다. 로컬 권한에서 원본은 읽기·목록만 부여하고 파생 버킷에는 읽기·쓰기·목록을 부여한다. `s3-init`은 버킷을 생성하고 `s3`가 기동할 때 버킷별 신원 권한을 읽는다. 새 Compose 서비스 라벨로 기존 `s3` 컨테이너도 한 번 재생성해 이 변경을 적용한다. [Compose 운영 안내](../../../infra/compose/README.md#로컬-원본-버킷) · [신원 구성](../../../infra/compose/lib.sh) · [Compose 설정](../../../infra/compose/docker-compose.yml)

`s3-check`는 고유 임시 키에 관리 신원으로 `If-None-Match: *` PUT을 보낸다. 같은 키에 다른 바이트로 조건부 PUT을 보내면 412를 요구한다. 공개 신원의 무조건 덮어쓰기, 새 원본의 조건부 생성과 기존 원본의 삭제에는 각각 403을 요구한다. 마지막으로 공개 신원으로 다시 받은 객체의 SHA-256을 최초 표본과 비교한다. [시험 스크립트](../../../infra/compose/scripts/check-objects.sh) · [S3 조건부 쓰기 응답 규약](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)

## 검증

| 실행 | 결과 |
|---|---|
| `bash infra/compose/smoke.sh` | Linux x86_64, Docker 29.9.1, Compose v5.8.1, 고정 SeaweedFS 4.48·AWS CLI 2.38.1. 정적 시험 33개(셸 검사 포함), 객체 권한 검사 20개와 `LIVE: PASSED` 확인. [실행 로그 발췌](compose-smoke.log) |
| 기존 Compose 설정과 원본 `Write` 권한으로 기동한 뒤 현재 `s3-check` 실행 | 조건부 재쓰기는 412를 반환했다. 공개 신원의 무조건 덮어쓰기·조건부 생성·삭제가 성공해 검사 종료 코드는 1이었다. 현행 `up.sh`로 전환 시 `s3` 컨테이너가 교체되고 기존 원본 바이트가 보존됐다. 새 구성으로 `s3-check`가 통과했고 다시 `up.sh`를 실행했을 때 같은 컨테이너가 유지됐다. [전환 검증 로그 발췌](compose-upgrade.log) |
| `python3 -m unittest discover -s tools/tests -v`와 `tools/daemon/runner_verify/tests` | 각각 1,828개 중 1,822개 통과(선택 시험 6개 건너뜀), 81개 통과 |
| `cargo test --all --locked --offline` | Rust 시험 566개 통과, 1개 무시. 별도 순서 시험·시나리오 API·온톨로지 실행기는 각각 2·4·4개 통과 |
| `check_product_purpose.py`, `spec_check.py`, `workflow_check.py`, `git diff --check` | 통과 |

감리 수정 1차에서 `bash infra/compose/smoke.sh`를 다시 실행했다. 정적 시험 33개와 S3 권한 검사 20개가 통과했고 `LIVE: PASSED`로 끝났다. 조건부 재쓰기 412, 공개 신원의 덮어쓰기·생성·삭제 403, S3로 다시 읽은 원본의 SHA-256 일치를 확인했다.

## 남은 범위

`s3-check`의 검증 범위는 S3 API다. 필러 포트를 호스트에 게시하지 않아도 `public-zone`과 `private-zone`의 컨테이너는 필러에 접근할 수 있다. 현재 기본 구성에서 이 경로는 S3 자격 증명 없이 원본을 변경할 수 있다. [Compose의 알려진 한계](../../../infra/compose/README.md#알려진-한계와-선택)

로컬 S3 API에서 관리 신원에는 원본의 무조건 쓰기와 삭제 권한이 있고 로컬 보존 잠금·버전 관리는 설정하지 않았다. R2 보관 도구의 조건부 PUT과 R2 버킷의 잠금은 별개로 검증한다. R2의 쓰기 토큰을 통한 덮어쓰기·삭제의 저장소 단 차단에는 O14 승인이 필요하다. 이번 검증에는 실제 R2 요청이 없으며 P02·P03의 실제 공시 확보율과 관측 목록 대조 증거는 제품 목적 대응표를 따른다. [ADR-0016](../../../docs/decisions/ADR-0016-원본-보관소-R2.md) · [R2 잠금 정책](../../../infra/r2/README.md#4-버킷-잠금-정책-초안-o14-승인-전-적용하지-않음) · [제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)
