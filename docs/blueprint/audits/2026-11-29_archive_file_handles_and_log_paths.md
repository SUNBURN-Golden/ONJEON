# Audit 8 표본 CSV 파일 수명과 로그 경로

`audit8-unclosed-files-and-log-paths` · 2026-11-29 · BLUEPRINT §4 L1 · 09 P02·P03

과거 경고가 보고된 `archive-samples`, `fetch`, `verify_sources.rows()`는 기준 코드에서 모두 `source_archive.read_sample_csv()`를 사용한다. `with path.open(encoding="utf-8", newline="")` 안에서 헤더를 검사하고 행을 모두 읽는다. 기존 구현을 유지하고, 새 회귀 시험은 실제 파일 객체를 호출 이후까지 참조해 가비지 컬렉션 전에 닫혔는지 확인한다. 두 보관 명령의 정상·헤더 오류와 검증기의 정상 반환을 각각 검사한다.

데몬의 M8 절대 경로 거부 사례에는 합성 루트 `/mock-checkout/`를 사용한다. 로컬 모의 실행에서 R-01 거부를 유지하며, 텍스트·JSON 출력과 커밋 대상 보고서에 합성 경로가 표시되는지 시험한다. 전체 모의 보고서와 단위 시험 로그를 현재 소스 해시로 재생성했다. [모의 보고서](../../../tools/daemon/reports/dry_run.log) · [단위 시험 로그](../../../tools/daemon/reports/unittest.log)

과거 VM 로그 원본 `docs/vm_check/2026-10-16/unittest_tools_tests.log`는 이 작업의 허용 경로 밖에 있다. 가린 사본은 작업 트리 경로 8곳과 임시 디렉터리 경로 2곳을 치환했다. 당시 경고, 시험 305개와 건너뛰기 6개의 결과를 보존했다. 원본에는 경로 치환이 필요하다. [경로를 가린 과거 로그](../../../tools/evidence/audit8-unclosed-files-and-log-paths/unittest_tools_tests.redacted.log)

## 검증

```sh
python3 -W always::ResourceWarning -m unittest \
  tools.tests.test_source_archive_commands tools.tests.test_source_archive.ConfinedPath \
  tools.tests.test_verify_sources \
  tools.tests.test_daemon_dry_run.Cli.test_absolute_path_rejection_uses_a_synthetic_path_in_reports
```

- 관련 시험 74개 중 71개가 통과했다. 로컬 보관본과 `pdftotext`가 필요한 3개를 건너뛰었다. 실행 출력에 `ResourceWarning`은 없었다.
- 공통 판독기에서 컨텍스트 관리를 제거한 메모리 변이는 파일 수명 단언 다섯 곳에서 실패했다. M8에서 작업 경로 형태를 되살린 변이도 보고서 시험이 검출했다.
- 데몬 전체 모의 실행은 필수 시험 ID 33개와 검사 695건을 통과했다. 가린 과거 로그와 재생성한 데몬 보고서에서 호스트 경로를 검사했다.
- 전체 Python 도구 시험은 `PYTHONWARNINGS=always::ResourceWarning`과 사전 빌드한 온톨로지 실행기를 사용했다. 1,830개 중 1,824개가 통과했고, 로컬 원본이 필요한 5개와 구버전 botocore 전용 1개를 건너뛰었다. 출력에 `ResourceWarning`은 없었다.
- 데몬 단위 시험 319개, 실행기 검증 시험 81개, CI 도구 시험 21개가 통과했다. 실행기 검증의 `DrainPoisonMessage` HTTP 사례에서 파이프 종료 관련 `ResourceWarning` 두 건이 출력됐다.
- Rust 작업 공간 566개, 삽입 순서 2개, 시나리오 API 4개, 온톨로지 실행기 4개가 통과했다. ABox 픽스처 재생성 시험 1개는 무시로 등록돼 있다. `cargo fmt`, `cargo clippy`, 제품 목적 연결과 설계 묶음 검사도 통과했다.

실제 공시 문서 확보율과 R2 관측 목록 대조는 09의 P02·P03 완료 증거를 따른다. [09 제품 목적 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)
