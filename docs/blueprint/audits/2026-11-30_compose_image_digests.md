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

## 2차 리뷰 반영 검증

비밀값 검사는 YAML 별칭의 원본 노드를 추적한다. 서비스 이미지와 라벨이 같은 노드를 참조하면 원문의 다이제스트 전체를 검사한다. 직접 선언한 이미지 앵커, 최상위 공유 스칼라, 라벨에도 병합한 공유 맵을 두 Compose 파일의 검사 경로에서 확인했다. 수정 전에는 6개 회귀 사례가 모두 실패했다. Compose 2.26.1의 `config --format json`으로 이미지와 라벨에 같은 값이 해석되는 사례 및 기본 서비스 8개와 갱신 픽스처의 이미지 고정을 확인했다.

시스템 Python에 PyYAML이 없는 환경에서 T-OP-01 명령은 새 가상 환경에 고정 버전의 PyYAML을 설치한 뒤 정적 시험 48개와 실제 기동 시험을 통과했다. Linux에서 Docker Engine 26.1.5, Compose 2.26.1, ShellCheck 0.10.0으로 실행했고 `LIVE: PASSED`와 종료 코드 0을 확인했다. [T-OP-01 시험 명령](../proposals/설계검토_결과/tasks.json) · [Compose 시험 안내](../../../infra/compose/README.md#시험).

같은 환경에서 README의 기본 실행 블록과 18334 포트 재현 블록을 각각 새 셸에서 실행했다. 두 실행 모두 정적 시험 48개와 실제 기동 시험을 통과했다. 갱신 뒤 공개 S3는 18334를 유지했고 개인 S3는 32778을 배정받았다. 두 실행 모두 시험 자원 정리를 확인한 뒤 `LIVE: PASSED`와 종료 코드 0을 반환했다.

저장소 회귀 시험은 Python 도구 1,829개와 실행기 81개, Rust 작업 공간 및 문서 566개, 별도 Rust 10개가 통과했다. 기존 Python 6개와 Rust 1개를 건너뛰었다. 작업 계약 검사 `spec_check.py`의 기계 검사 47개와 존재 검사 72개, 기관 원장 검사도 통과했다.

## 4차 리뷰 반영 검증

비밀값 검사는 YAML 스칼라 토큰 안에 연속해서 적힌 이미지 다이제스트를 가린다. 이미지 앵커 뒤의 주석과 블록 스칼라 헤더의 주석은 검사 대상에 남는다. 줄을 나눈 이미지 값이 원래 고정값으로 해석되고 앵커 뒤 주석에도 같은 값이 있는 회귀 시험을 추가했다. 수정 전에는 두 Compose 파일의 검사 경로에서 주석의 값을 놓쳤고, 수정 후에는 두 경로 모두 탐지했다. 실제 설정 두 파일의 복사본에서도 모든 서비스의 이미지 고정값이 원본과 일치하고 주석의 다이제스트가 탐지되는 것을 확인했다.

격리된 Linux amd64에서 `ONJEON_SMOKE_SKIP_STATIC=0 ONJEON_SMOKE_STATIC_ONLY=0 bash infra/compose/smoke.sh`를 실행했다. ShellCheck 0.10.0을 포함한 정적 시험 50개가 통과했다. Docker Engine 26.1.5와 Compose 2.26.1로 세 고정 이미지를 새로 가져왔고, 갱신·권한·양방향 격리·시험 자원 정리를 확인했다. `LIVE: PASSED`와 종료 코드 0을 확인했다.

저장소 회귀 시험은 Python 도구 1,829개와 실행기 81개, Rust 작업 공간 및 문서 566개, 별도 Rust 10개가 통과했다. 기존 Python 6개와 Rust 1개를 건너뛰었다. Python 도구 시험은 저장소 밖 임시 파일을 검사하므로 시스템 임시 디렉터리에 별도 디렉터리를 만들어 다시 실행했다. 작업 계약 검사와 기관 원장 검사도 통과했다.
