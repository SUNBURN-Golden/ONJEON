# Audit 8 — 로컬 Compose 이미지 다이제스트

`audit8-compose-image-digests` · 2026-11-30 KST · T-OP-01

기존 버전 태그에 멀티플랫폼 인덱스 다이제스트를 추가했다. Docker Hub에서 태그와 다이제스트로 각각 같은 인덱스를 받아 응답 본문의 SHA-256을 계산하고 `Docker-Content-Digest` 헤더와 대조했다. 세 인덱스 모두 `linux/amd64`와 `linux/arm64`를 포함한다. 갱신 시험의 이전 `s3` 서비스는 기본 구성과 같은 SeaweedFS 이미지를 사용한다. [Compose 설정](../../../infra/compose/docker-compose.yml) · [갱신 픽스처](../../../infra/compose/tests/legacy-compose.yml) · [Docker Hub 레지스트리 API](https://docs.docker.com/reference/api/registry/latest/operations/GetImageManifest/).

## 검증

| 검사 | 결과 |
|---|---|
| Compose 2.26.1의 `config --format json` | `check` 프로필을 포함한 기본 서비스 8개와 갱신 픽스처의 `s3`가 지정된 다이제스트를 사용한다. |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | ShellCheck 0.10.0을 포함한 정적 시험 42개 통과. 두 설정에서 다이제스트를 빼거나 63자리로 줄인 변이 4개를 고정 검사에서 거부했다. |
| `ONJEON_SMOKE_SKIP_STATIC=0 ONJEON_SMOKE_STATIC_ONLY=0 bash infra/compose/smoke.sh` | 격리된 Linux amd64에서 Docker Engine 26.1.5와 Compose 2.26.1로 고정 이미지를 가져와 실행했다. 이전 포트·볼륨 보존, DB와 S3 권한 및 양방향 네트워크 격리, 원본 덮어쓰기 거부, 시험 자원 정리를 확인했다. `LIVE: PASSED`, 종료 코드 0. |
| 저장소 회귀 시험 | Python 도구 시험 1,828개 통과, 기존 6개 건너뜀. 실행기 시험 81개 통과. Rust 작업 공간 시험과 문서 시험 566개 통과, 픽스처 재생성 시험 1개 건너뜀. 별도 순서 보존·시나리오 API·온톨로지 실행기 시험 10개 통과. |

[정적 회귀 시험](../../../infra/compose/tests/test_compose_static.py) · [09 제품목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).

## 1차 리뷰 반영 검증

정적 시험은 YAML 병합을 적용한 뒤 두 설정의 서비스별 `image`를 확인한다. 비밀값 검사에서는 실제 서비스 이미지가 참조하는 직접 선언과 최상위 공유 앵커의 다이제스트만 원문에서 가린다. 리뷰 재현용으로 `db-public`에 큰따옴표로 감싼 `"image"` 키와 태그만 있는 값을 추가하자 고정 검사가 거부했다. `labels.image`에 넣은 합성 64자리 값은 같은 값이 서비스 이미지에도 있어도 탐지했다. 두 변이는 이전 검사에서 통과했다. 라벨로 병합한 공유 앵커의 `image` 값도 계속 검사한다.

| 검사 | 결과 |
|---|---|
| Compose 2.26.1 `--profile '*' config --format json` | 기본 서비스 8개와 갱신 픽스처의 `s3` 모두 태그·다이제스트로 고정되었다. |
| `python3 -I -m unittest discover -s infra/compose/tests -v` | PyYAML 6.0.3 환경에서 ShellCheck 0.10.0을 포함한 정적 시험 47개 통과. |
| `ONJEON_SMOKE_SKIP_STATIC=0 ONJEON_SMOKE_STATIC_ONLY=0 bash infra/compose/smoke.sh` | 격리된 Docker Engine 26.1.5와 Compose 2.26.1로 세 고정 이미지를 가져왔다. 갱신, 권한, 양방향 격리, 시험 자원 정리까지 통과했다. `LIVE: PASSED`, 종료 코드 0. |
| 저장소 회귀 시험 | Python 도구 시험 1,829개 통과·기존 6개 건너뜀. 실행기 시험 81개, Rust 작업 공간 및 문서 시험 566개, 별도 Rust 시험 10개 통과. 기존 Rust 픽스처 재생성 시험 1개 건너뜀. CI 구성 시험 7개와 원장 시험 96개도 통과했다. |
