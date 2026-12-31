# Audit 6: 제품 과제의 필수 ID 실행 누락 차단

2026-11-17 · 노드 `audit6-prose-test-coverage-guard` · BLUEPRINT §13 / ADR-0019

지적은 제품 과제의 `시험 …` 설명이 실행되지 않아 `required_test_ids` 선언만으로
시험 누락을 숨길 수 있다는 것이다.
T-OP-00·T-OP-09는 각각 기존 데몬 검증 절차를 따른다. 나머지 과제는 각자의
필수 ID를 검증한다. 여러 과제에서 요구하는 같은 ID도 과제마다 따로 검사한다.
오프라인 파일럿 T-DT-08의 최종 관문 제외는 유지한다.

두 데몬 과제를 제외한 모든 과제의 `tests`와 개별 `done_criteria`에
`python3 -I tools/task_test_coverage.py --task <과제 ID>`를 추가했다.
시험 등록·어댑터를 쓸 과제별 `tools/task_tests/<과제 ID>/**`만 허용·충돌 경로에
추가했다. G12d는 이 명령·완료 기준·경로가 빠지면 실패한다. 설명의 ID와
필수 ID도 과제별로 정확히 일치해야 하므로 다른 과제에 같은 ID가 남아 있어도
누락을 감출 수 없다. `common_done_criteria`의 채택 상태는 변경하지 않는다.

ID가 없던 수동 증거 설명 5개에 명시적 ID를 부여했다. T-KN-06의 실제 제공자
실행, T-OP-03의 실측, T-OP-06의 보안 점검, T-UX-01의 사용자 시험,
T-OP-07의 운영 기록은 증거 내용 검증 시험도 작성해야 한다. 이 시험은 실제 수행과
기존 결정 관문·승인·사전 고정 수락 수치를 대신하지 않는다. T-CT-08의 기존
`amount-evidence-axes-required` 설명도 필수 목록에서 누락되어 있어 등록했다.
T-KN-05의 `O03-label-promotion`, T-OP-08의 `evidence-provenance-recorded`와
`ux-confirmation-round-passed`도 기존 설명 그대로 해당 과제의 필수 목록에 연결했다.
03 작업명세의 허용 경로·시험 명령·필수 ID·완료 기준에 이 변경을 반영했다.

등록 파일의 같은 소스 트리로 ID 검사와 실행을 수행하므로 같은 초에 같은 크기로 바뀐 파일도 최신 내용으로 검증한다.
시험 클래스나 인스턴스에서 재정의한 assertion은 집계하지 않는다.
과제 완료 명령은 `coverage.py`의 리터럴 `TEST_IDS`와 필수 목록을 양방향으로
대조하고, 각 ID의 로컬 unittest 메서드를 실제 실행한다. 누락·미등록·중복 ID,
하나의 메서드를 여러 ID에 재사용(별칭·상속으로 같은 함수를 가리키는 경우 포함),
등록 파일·함수 부재, 실패·오류·skip·예상 실패,
실행 개수 불일치와 assertion 없는 빈 시험은 종료 코드 1이다. assertion은 등록된
시험 메서드 실행 중에만 집계하므로 `setUp`·`tearDown`·cleanup 픽스처의
assertion이 빈 메서드를 통과시키지 않는다. 모듈·클래스 준비 단계의 skip도
통과하지 않는다. 필수 목록이 빈 과제는 빈 목록임을 명시하며,
남은 등록 파일을 무시하거나 ID 없는 설명을 통과시키지 않는다.

[등록 작성법](../../../tools/task_tests/README.md)은 Rust·Flutter·웹 네이티브 시험을
unittest 어댑터에서 호출할 때 실제 시험 개수·상태·결과와 변이를 검사하도록 요구한다.
ID 일치와 assertion 호출이 제품 요구의 의미 정확성까지 보증하지는 않는다.
네이티브 필터가 0개 시험을 실행하지 않는지, 실제 결과·증거를 검증하는지는
과제별 구현·리뷰의 책임이다.

## 재검증

```sh
python3 -m unittest tools.tests.test_task_test_coverage -v
python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
```

G12c는 계속 09 §6의 필수 ID 목록을 대조한다. G12d와 회귀 시험은 작업 계약과
검사 장치의 동작을 검증한다. 필수 ID가 없는 과제의 빈 목록 출력은 시험 통과
증거로 집계하지 않는다. 제품 과제와 09 P01~P20의 완료 여부는 기존 증거 기준을 따른다.
