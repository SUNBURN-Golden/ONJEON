# Audit 9 보관소 예산 예외의 루프백 제한

`audit9-emulator-fallback-skips-budget-gate` · 2026-12-03 · BLUEPRINT §4 L1 · 09 P02·P03 · ADR-0017

Audit 8의 호스트 허용 목록이 이미 적용되어 있었다. `--endpoint-url` 또는 `ONJEON_S3_ENDPOINT`로 지정한 임의의 원격 호스트는 작업 파일 유무와 관계없이 SDK 클라이언트 생성 전에 거부한다. HTTPS R2의 일반 보관 요청에는 예산 작업이 필요하다.

HTTP(S) `localhost`, `localhost.`, `127.0.0.1` 입력은 SDK 클라이언트를 만들기 전에 숫자 주소 `127.0.0.1`로 정규화한다. 이름 조회 없이 직접 연결하며 프록시를 사용하지 않고 버킷 이름을 경로에 넣는다. HTTPS 에뮬레이터의 인증서는 `127.0.0.1`에 대해 유효해야 한다. `127.0.0.1.`은 DNS 이름으로 해석될 수 있어 거부한다. R2 호스트에는 DNS 말미 점을 허용한다.

재검토에서 SDK가 `localhost.`를 주소 조회에 그대로 넘기는 것을 확인했다. RFC 6761은 이름 해석기가 `localhost.`에 루프백 주소를 반환하도록 권고한다. [RFC 6761 §6.3](https://www.rfc-editor.org/rfc/rfc6761.html#section-6.3).

## 검증

```sh
python3 -m unittest discover -s tools/tests -p test_store_provider.py -v
python3 -m unittest discover -s tools/tests -p 'test_r2_budget*.py' -v
python3 tools/evidence/audit5-archive-provider-classification/check_provider_mutation.py
```

- 제공자 시험 34개 중 33개가 통과했고, 구버전 botocore 전용 사례 1개를 건너뛰었다. 새 시험은 `socket.getaddrinfo`에서 숫자 주소 이외의 인수를 거부한다. 수정 전에는 `localhost.`와 `localhost` 입력이 그 지점에서 실패했다. 수정 후 허용 입력 세 가지 모두 예산 작업 없이 `127.0.0.1`에 바인딩된 HTTP 스텁에서 객체를 읽었다. 프록시와 가상 호스트 방식을 설정한 경우에도 HTTP(S) 요청 URL은 숫자 주소와 버킷 경로를 사용했고 프록시는 선택되지 않았다.
- 수동 루프백 TLS 확인에서 `https://localhost.` 입력으로 `127.0.0.1` IP 주소가 포함된 인증서를 검증하고 객체를 읽었다. 인증서가 `localhost` DNS 이름만 포함한 경우에는 TLS 검증에서 거부했다.
- `source_archive.py listing`은 사용자 지정 원격 호스트를 CLI·환경 변수와 작업 파일 유무의 조합 네 가지 모두에서 거부했다. 보관소 및 예산 원장 SDK 클라이언트와 목록 파일이 생성되지 않았다. 임의 호스트를 `emulator`로 반환하는 옛 분기를 메모리에서 복원하자 CLI 시험을 포함한 네 시험이 변이를 검출했다.
- R2 예산 시험 95개가 통과했다. HTTPS R2에 작업이 없으면 클라이언트 생성 전에 멈추고, DNS 말미 점이 있는 R2 주소에도 계량기가 연결되는 것을 확인했다.
- Python 도구 시험 전체 재실행에서 1,867개 중 1,861개가 통과했다. 보관 원본이 필요한 5개와 구버전 botocore 전용 1개를 건너뛰었다. 첫 실행에서 데몬 정적 검사 하위 사례 하나가 30초 제한을 넘겼고, 단독 재실행과 전체 재실행에서 통과했다. 데몬 실행기 시험 84개, 수집 도구의 Python·Rust 일치 시험 2개가 통과했다.
- Compose 정적 시험은 40개가 통과했고 ShellCheck 전용 1개를 건너뛰었다. Docker Compose가 없어 실제 기동은 건너뛰었다. Python 계약 생성 시험은 158개 중 156개가 통과했고, TypeScript와 Dart 도구가 필요한 2개를 건너뛰었다.
- Rust 1.98.1 오프라인 시험에서 작업 공간 567개, 삽입 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개가 통과했다. 작업 공간의 ABox 픽스처 재생성 시험 1개를 건너뛰었다. Rust 포맷·Clippy와 제품 목적 대응표, 설계 묶음, Blueprint 집계 검사도 통과했다.

시험은 모의 SDK 클라이언트, 요청 URL 생성, Stubber와 루프백 HTTP(S) 스텁을 사용했다. P02의 실제 공시 문서 확보율과 P03의 R2 관측 목록 대조는 각 행의 완료 증거로 확인한다. [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md).
