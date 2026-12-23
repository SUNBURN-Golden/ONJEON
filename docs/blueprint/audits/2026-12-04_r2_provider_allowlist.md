# Audit 4 보관소 제공자 제한

`audit4-r2-provider-allowlist` · BLUEPRINT §4 L1 · 09 P02·P03 · ADR-0016·0017

기존 호스트 허용 목록은 AWS와 임의 원격 주소를 거부했다. 루프백 주소도 `--emulator`를 명시한 경우에만 사용할 수 있도록 변경했다. `--endpoint-url`과 `ONJEON_S3_ENDPOINT`에 같은 조건을 적용한다. `source_archive.py`, `verify_sources.py`, `r2_budget.py`에서는 하위 명령 앞에 이 플래그를 지정한다. Python 호출은 `emulator=True`로 선택한다.

R2 호스트는 소문자로 바꾸고 DNS 말미 점 하나를 제거해 SDK에 전달한다. R2에는 플래그 유무와 관계없이 HTTPS, 예산 작업, R2 자격 증명과 계량을 적용한다. 업로드에는 조건부 쓰기와 SHA-256 체크섬을 사용한다. 저장 시 암호화는 R2가 자동 적용한다. [R2 운영 안내](../../../infra/r2/README.md)

## 검증

- `test_store_provider.py`는 CLI와 환경 변수로 지정한 루프백 주소가 기본적으로 거부되고 `--emulator` 지정 후에만 허용되는지 확인한다. 플래그와 예산 작업을 함께 지정해도 AWS와 임의 원격 주소는 SDK 클라이언트 생성 전에 거부한다.
- 같은 시험에서 말미 점과 대문자가 있는 R2 주소를 정규화해 SDK에 전달하는지 확인한다. HTTP, 예산 세션 누락, R2 자격 증명 누락을 차단하고, Stubber로 조건부 PUT·SHA-256 체크섬과 R2의 SSE 헤더 생략을 검사한다.
- `test_r2_budget.py`는 `emulator=True`를 전달해도 말미 점이 있는 R2에 예산 계량기가 연결되는지 확인한다. `test_r2_checkpoint.py`는 `--emulator`가 없으면 루프백 원장에 HTTP 요청을 보내지 않고, 지정하면 기존 체크포인트 복구와 정산이 성공하는지 확인한다.
- 메모리에서 과거의 원격 주소 허용 분기를 복원하자 회귀 시험 4개가 이를 검출했다. 플래그 검사와 SDK URL 정규화를 각각 제거한 경우에도 해당 회귀 시험 2개씩이 실패했다.

| 시험 명령 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -p test_store_provider.py -v` | 34개 통과. 구버전 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/tests -p 'test_source_archive*.py' -v` | 76개 통과 |
| `python3 -m unittest discover -s tools/tests -p 'test_r2_budget*.py' -v` | 94개 통과 |
| `python3 -m unittest discover -s tools/tests -v` | 1,900개 통과. 실제 보관 원본이 필요한 5개와 구버전 botocore 전용 1개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 84개 통과 |
| `cargo test --all --locked --offline` | 568개 통과. ABox 픽스처 재생성 1개 건너뜀 |

시험에 모의 SDK 클라이언트, Stubber와 루프백 HTTP 스텁을 사용했다. 실제 공시 문서 확보율과 R2 관측 목록 대조는 09의 각 행에 명시된 완료 증거로 확인한다. [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)
