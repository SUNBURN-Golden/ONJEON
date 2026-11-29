# Audit 8 — 원본 보관·복원 SHA-256 검증

`audit8-archive-integrity-order` · BLUEPRINT L1·I6·M1 · 09 P02·P03

## 적용과 회귀 검증

- `archive-samples`는 해당 `samples.csv` 행과 캐시 바이트의 SHA-256을 대조한 뒤, 그때 읽은 바이트를 저장한다. 해시가 다른 행에는 원본·관측·파생물을 쓰지 않는다. 다른 표본과 바이트를 바꾼 경우와 검사 직후 캐시가 바뀐 경우를 시험했다. [보관 순서 시험](../../../tools/tests/test_source_archive_commands.py), [R2 모의 PUT 시험](../../../tools/tests/test_source_archive_upload_r2.py)
- `fetch`는 내려받은 바이트를 직접 해시한다. 일치한 경우에 복원 경로를 만들거나 파일을 쓰며, 불일치는 종료 코드 1을 반환한다. 모의 R2 응답이 기대 해시를 메타데이터로 제공해도 변조된 본문을 거부하고, 앞서 검증한 파일을 보존한다. [R2 모의 GET 시험](../../../tools/tests/test_source_archive_fetch_r2.py)
- `add-observation --extra`는 `sha256`, `url`, `object_key` 등 예약 필드 7개를 저장소 접근 전에 거부한다. 예약 키 검증을 모의 우회해도 직렬화한 핵심 값과 원본 객체 연결이 보존되며, 과거 순서의 JSON을 재실행해도 바이트가 일치한다. [CLI 시험](../../../tools/tests/test_source_archive_commands.py), [관측 병합 시험](../../../tools/tests/test_source_archive.py)
- 공유 검사기가 `^[0-9a-f]{64}$`를 전체 문자열에 적용한다. `archive-samples`, `fetch`, `verify`는 모든 표본의 SHA-256 형식을 보관소 초기화 전에 검증하고, `materialize`는 이 검사를 보관소와 로컬 캐시 양쪽에 적용한다. 대문자·혼합 대소문자·개행·경로 구분자·누락 열을 거부한다. 뒤쪽 행이 잘못되면 앞선 행도 저장소 조회, 캐시 경로 계산, 임시 파일 생성에 도달하지 않는지 확인했다. [CSV·재현 경계 시험](../../../tools/tests/test_samples_csv_validation.py)

## 실행 증거

새 CSV·`materialize` 회귀 시험은 수정 전 각각 실패했다. 수정 후 아카이브,
CSV 검증, 재현 경로, 출처 검증 시험이 통과했다. 기존 변이 검사에서도
보관·복원 해시 검사 제거 및 쓰기 뒤 이동, CSV 행 검사 제거와 길이만 검사하는
변이를 검출했다. [보관·복원 변이 검사](../../../tools/evidence/audit6-archive-verify-before-put/check_mutations.py), [CSV 변이 검사](../../../tools/evidence/audit5-samples-sha256-format-check/check_hash_mutations.py)

| 실행 | 결과 |
|---|---|
| `python3 -m unittest discover -s tools/tests -v` | 1,824개 실행, 1,818개 통과, 기존 건너뜀 6개 |
| `python3 -m unittest discover -s tools/tests -p 'test_source_archive*.py' -v` | 76개 통과 |
| 같은 발견 명령의 `test_samples_csv_validation.py`, `test_reproduce_paths.py`, `test_verify_sources.py` | 72개 실행, 69개 통과, 로컬 원본이 필요한 3개 건너뜀 |
| `python3 -m unittest discover -s tools/daemon/runner_verify/tests -v` | 81개 통과 |
| `cargo test --all --locked --offline` | 566개 통과, 기존 무시 1개 |
| 잠금 파일을 사용한 Rust `order-tests`, `scenario-api`, 온톨로지 실행기 시험 | 각각 2개, 4개, 4개 통과 |
| `validation_check.py` 및 `--selftest`, `spec_check.py`, `vocab_check.py` | 표본 14건 내부 일관성, 변이 40개, 설계 묶음 검사 119개, 공유 어휘 검사 통과 |

Python 전체 재실행에는 작업 트리에서 빌드한 온톨로지 실행기와 시스템 기본 임시 경로를
사용했다. 첫 실행에서 작업 트리 안으로 임시 경로를 지정해 실패한 온톨로지 격리 시험
3개도 재실행에서 통과했다.

검증에는 임시 CSV·합성 원본·로컬 저장소·모의 R2를 사용했다. 실제 공시 문서 확보율,
R2 관측 목록 대조, 변경 재처리 및 출시 판정은 대응표의 완료 증거를 따른다.
[09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)
