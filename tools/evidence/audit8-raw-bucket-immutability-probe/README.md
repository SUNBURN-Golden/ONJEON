# Audit 8 로컬 원본 버킷 덮어쓰기 검증

기존 SeaweedFS 신원 파일은 `public-zone`에 원본 버킷의 `Write`를 허용했다. 병합 후 공개 앱에는 원본 읽기·목록과 파생 읽기·쓰기·목록만 부여하고 개인 앱은 별도 서버의 개인 버킷을 사용한다. 영역별 초기화는 버킷을 생성한다. 이미 분리된 환경에서는 서비스 라벨 변경으로 `s3-public`이 한 번 교체되고 공개 볼륨을 유지한 채 새 신원 파일을 읽는다. 분리 전 공유 볼륨은 일반 갱신에서 보존된다. [Compose 운영 안내](../../../infra/compose/README.md#로컬-원본-버킷) · [신원 구성](../../../infra/compose/lib.sh) · [Compose 설정](../../../infra/compose/docker-compose.yml)

`smoke.sh`는 공개 초기화 클라이언트에서 공개 관리 신원으로 고유 임시 키에 `If-None-Match: *` PUT을 보내고, 같은 키에 다른 바이트로 조건부 PUT을 재시도해 412를 요구한다. 공개 앱 클라이언트는 자기 키와 표본 키를 사용한다. 무조건 덮어쓰기, 새 원본의 조건부 생성과 기존 원본의 삭제에는 각각 403을 요구하고 공개 앱이 다시 받은 객체의 SHA-256과 원본 목록을 확인한다. 공개 관리 신원이 두 시험 키를 정리한다. [스모크 진입점](../../../infra/compose/smoke.sh) · [시험 스크립트](../../../infra/compose/scripts/check-objects.sh) · [S3 조건부 쓰기 응답 규약](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)

## 병합 구성 검증

수정 3차의 `ONJEON_SMOKE_LEGACY_PORT=18334 bash infra/compose/smoke.sh`는 정적 시험 41개와 실제 기동을 통과했다(`LIVE: PASSED`). 원본 조건부 재쓰기 412, 공개 앱의 덮어쓰기·생성·삭제 403, 원본 SHA-256 일치, 파생·개인 버킷 쓰기·읽기, 네 저장소 포트의 양방향 격리와 이전 공유 볼륨의 종료·삭제 동작을 확인했다. [실행 로그 발췌](compose-merge.log)

분리된 main의 원본 `Write` 권한으로 실행한 대조 시험에서는 공개 앱의 세 쓰기 요청이 성공해 검사가 실패했다. 병합 구성의 `up.sh`로 바꾸자 공개 서버가 기존 볼륨으로 다시 기동했고 개인 저장소 컨테이너는 유지됐다. 공개 앱의 세 요청은 403을 받았고, 갱신 전 저장한 별도 원본 표본의 해시는 그대로였다. `up.sh`를 재실행해 공개 저장소 컨테이너와 고정 포트 18333이 유지됨을 확인했다. [대조·갱신 로그 발췌](compose-merge.log)

Python 도구 시험은 1,828개 중 1,822개 통과(선택 시험 6개 건너뜀), 데몬 실행기 시험은 81개 통과했다. Rust 작업 공간 시험은 566개 통과(1개 무시), 별도 순서 시험·시나리오 API·온톨로지 실행기는 각각 2·4·4개 통과했다.

## 분리 전 공유 저장소 검증

| 실행 | 결과 |
|---|---|
| `bash infra/compose/smoke.sh` | Linux x86_64, Docker 29.9.1, Compose v5.8.1, 고정 SeaweedFS 4.48·AWS CLI 2.38.1. 정적 시험 33개(셸 검사 포함), 객체 권한 검사 20개와 `LIVE: PASSED` 확인. [실행 로그 발췌](compose-smoke.log) |
| 기존 Compose 설정과 원본 `Write` 권한으로 기동한 뒤 현재 `s3-check` 실행 | 조건부 재쓰기는 412를 반환했다. 공개 신원의 무조건 덮어쓰기·조건부 생성·삭제가 성공해 검사 종료 코드는 1이었다. 현행 `up.sh`로 전환 시 `s3` 컨테이너가 교체되고 기존 원본 바이트가 보존됐다. 새 구성으로 `s3-check`가 통과했고 다시 `up.sh`를 실행했을 때 같은 컨테이너가 유지됐다. [전환 검증 로그 발췌](compose-upgrade.log) |
| `python3 -m unittest discover -s tools/tests -v`와 `tools/daemon/runner_verify/tests` | 각각 1,828개 중 1,822개 통과(선택 시험 6개 건너뜀), 81개 통과 |
| `cargo test --all --locked --offline` | Rust 시험 566개 통과, 1개 무시. 별도 순서 시험·시나리오 API·온톨로지 실행기는 각각 2·4·4개 통과 |
| `check_product_purpose.py`, `spec_check.py`, `workflow_check.py`, `git diff --check` | 통과 |

감리 수정 1차에서 `bash infra/compose/smoke.sh`를 다시 실행했다. 정적 시험 33개와 S3 권한 검사 20개가 통과했고 `LIVE: PASSED`로 끝났다. 조건부 재쓰기 412, 공개 신원의 덮어쓰기·생성·삭제 403, S3로 다시 읽은 원본의 SHA-256 일치를 확인했다.

## 남은 범위

원본 권한 검증 범위는 S3 API다. 분리 후 각 영역은 자체 filer 포트에 도달할 수 있다. 같은 영역의 직접 filer 접근에는 S3 신원 권한이 적용되지 않으며, 익명 쓰기 차단 여부는 이번 시험 범위 밖이다. 신뢰된 Linux Docker 호스트는 두 서버의 미게시 보조 포트에 접근할 수 있다. [Compose의 알려진 한계](../../../infra/compose/README.md#알려진-한계와-선택) · [호스트 접속 검증](../../../infra/compose/evidence/audit8-s3-upgrade.log)

로컬 S3 API에서 관리 신원에는 원본의 무조건 쓰기와 삭제 권한이 있고 로컬 보존 잠금·버전 관리는 설정하지 않았다. R2 보관 도구의 조건부 PUT과 R2 버킷의 잠금은 별개로 검증한다. R2의 쓰기 토큰을 통한 덮어쓰기·삭제의 저장소 단 차단에는 O14 승인이 필요하다. 이번 검증에는 실제 R2 요청이 없으며 P02·P03의 실제 공시 확보율과 관측 목록 대조 증거는 제품 목적 대응표를 따른다. [ADR-0016](../../../docs/decisions/ADR-0016-원본-보관소-R2.md) · [R2 잠금 정책](../../../infra/r2/README.md#4-버킷-잠금-정책-초안-o14-승인-전-적용하지-않음) · [제품 목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)
