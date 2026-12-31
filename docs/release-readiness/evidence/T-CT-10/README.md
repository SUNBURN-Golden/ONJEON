# T-CT-10 공유 계약 합성 검증

계약 0.2.0에서 다섯 객체를 확인했다. 이 판은 이미 작업 공간과 두 Cargo.lock에 반영되어 있다. 별도 태그를 만들지 않았다. 아래 결과는 합성 자료에 한정된다. 실제 공시 표 적재·코드 판정·릴리스 승인을 증명하지 않는다.

| 재현 명령 | 관찰한 결과 |
|---|---|
| `python3 -I packages/schemas/codegen/gen.py --check` | 생성 파일 일치 |
| `python3 -I -m unittest discover -s packages/schemas/codegen/tests -p test_schemas.py` | 스키마와 합성 자료 검사 통과 |
| `python3 -I tools/task_test_coverage.py --task T-CT-10` | Rust 필수 시험 5개 실행, 실패·건너뜀 0개 |
| `ONJ_REQUIRE_TOOLCHAINS=1 bash packages/schemas/codegen/build_check.sh` | Rust 빌드, TypeScript 타입 검사·디코딩, Dart 분석·왕복 통과 |
| `ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest` | 실제 기준판 `contracts-0.1.0` 대비 다섯 타입 추가는 호환. 다른 변경은 0.2.0의 선언된 비호환 변경으로 판정하여 구판 클라이언트 실행은 생략 |

원본 ID·보관 키·관측 해시를 바꾼 사례, 같은 바이트를 다른 시각에 관측한 이력, 구획·경로·쪽·추출 판의 불일치, 동일 코드의 다른 개정판과 판정 정보 누락, 공시 표의 관측 시각 누락·뒤집힌 구간을 [Rust 시험](../../../../packages/schemas/src/tests.rs)의 `m1_` 함수로 검증했다. [등록 파일](../../../../tools/task_tests/T-CT-10/coverage.py)이 필수 ID와 실행 결과를 대조한다.
