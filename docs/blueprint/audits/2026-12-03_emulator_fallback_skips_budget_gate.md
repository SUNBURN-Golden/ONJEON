# Audit 9 보관소 예산 예외의 루프백 제한

`audit9-emulator-fallback-skips-budget-gate` · 2026-12-03 · BLUEPRINT §4 L1 · 09 P02·P03 · ADR-0017

Audit 8의 호스트 허용 목록이 이미 적용되어 있었다. `--endpoint-url` 또는 `ONJEON_S3_ENDPOINT`로 지정한 임의의 원격 호스트는 작업 파일 유무와 관계없이 SDK 클라이언트 생성 전에 거부한다. HTTPS R2의 일반 보관 요청에는 예산 작업이 필요하다.

HTTP(S) `localhost`와 `127.0.0.1` 에뮬레이터는 프록시 없이 직접 연결하며 버킷 이름은 경로에 넣는다. 이전에는 공유 AWS 설정의 가상 호스트 방식이 버킷 이름을 호스트 앞에 붙였고, 환경 변수의 HTTP(S) 프록시도 선택할 수 있었다. `127.0.0.1.`은 DNS 이름으로 해석될 수 있어 거부한다. `localhost`와 R2 호스트에는 DNS 말미 점을 허용한다.

## 검증

```sh
python3 -m unittest discover -s tools/tests -p test_store_provider.py -v
python3 -m unittest discover -s tools/tests -p 'test_r2_budget*.py' -v
python3 tools/evidence/audit5-archive-provider-classification/check_provider_mutation.py
```

- 제공자 시험 33개 중 32개가 통과했고, 구버전 botocore 전용 사례 1개를 건너뛰었다. 수정 전에는 프록시·호스트 구성 2개와 `127.0.0.1.` 거부 사례가 실패했다. 수정 후 프록시와 가상 호스트 방식을 설정한 상태에서도 SDK의 요청 URL은 지정한 루프백 호스트와 버킷 경로를 유지했고, 프록시는 선택되지 않았다.
- `source_archive.py listing`은 사용자 지정 원격 호스트를 CLI·환경 변수와 작업 파일 유무의 조합 네 가지 모두에서 거부했다. 보관소 및 예산 원장 SDK 클라이언트와 목록 파일이 생성되지 않았다. 임의 호스트를 `emulator`로 반환하는 옛 분기를 메모리에서 복원하자 기존 변이 검사와 새 CLI 시험의 네 하위 사례가 모두 실패했다.
- R2 예산 시험 95개가 통과했다. HTTPS R2에 작업이 없으면 클라이언트 생성 전에 멈추고, DNS 말미 점이 있는 R2 주소에도 계량기가 연결되는 것을 확인했다.
- Python 도구 시험 1,866개 중 1,860개가 통과했다. 보관 원본이 필요한 5개와 구버전 botocore 전용 1개를 건너뛰었다. 데몬 실행기 시험 84개가 통과했다. Compose 정적 시험은 40개가 통과했고 ShellCheck 전용 1개를 건너뛰었다. Docker 실행 시험은 이 환경에서 실행할 수 없었다.
- Rust 1.98.1 오프라인 시험에서 작업 공간 567개, 삽입 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개가 통과했다. 작업 공간의 ABox 픽스처 재생성 시험 1개를 건너뛰었다. 제품 목적 대응표, 설계 묶음, Blueprint 집계 검사도 통과했다.

시험은 모의 SDK 클라이언트, 요청 URL 생성, Stubber와 루프백 HTTP 스텁을 사용했다. P02의 실제 공시 문서 확보율과 P03의 R2 관측 목록 대조는 각 행의 완료 증거로 확인한다. [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
