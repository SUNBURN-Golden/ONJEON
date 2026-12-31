# T-MB-03 모바일 실행 범위

**미완료.** 홈에 표시한 담보 상세는 한 화면으로 센다. 비교와 실제 사건, 두 안 비교의 단독 위젯 시험은 앱에서 해당 화면까지 이동한 증거로 세지 않는다.

## 재현

저장소 루트에서 Flutter SDK와 오프라인 패키지 캐시를 사용한다.

```sh
(
  cd apps/mobile
  flutter pub get --offline
  flutter analyze --no-pub
  flutter test --no-pub --reporter expanded --concurrency=1 \
    test/mobile_release_test.dart test/coverage_detail_test.dart \
    test/actual_event test/my_design test/accessibility_test.dart \
    test/states_test.dart compare/first_view_test.dart
)
python3 -I tools/task_test_coverage.py --task T-MB-03
```

Flutter 시험 43건이 통과했다. 마지막 명령은 필수 ID 네 개를 실행하고 미충족 범위 때문에 종료 코드 1을 반환했다. 로컬 재생은 `docs/gates/s1/mock/api.json`의 합성 응답과 생성된 Dart 모델을 사용한다. 실제 API 연결 시험은 `tools/gate/s1_mock.sh`에서 별도로 실행한다.

| 항목 | 관찰한 범위 |
| --- | --- |
| P15 | 홈 390×844에서 스크롤 전에 제목과 조건, 금액이 보인다. 같은 조항을 근거로 하는 단순 조건은 출처 버튼을 공유한다. 별도 조항을 넣으면 해당 행의 버튼이 그 조항을 연다. |
| P16 | 홈과 만약에에서 면책, 제외, 감액, 한도, 미확인 입력과 확인 주체가 결과 금액 앞에 표시된다. 별도 위젯 시험에서 숨김 변이를 검출했다. |
| P17 | JSON Schema, OpenAPI, S1 응답의 점수·순위 필드 및 중첩 변이를 검사했다. 홈과 만약에에서 사실과 입력을 읽고 금액으로 조항을 열었다. 추천 문구를 넣은 변이도 검사했다. |
| P19 | 홈의 200% 글자 크기, 제목 시맨틱, 글자와 아이콘 대비, 출처 활성화를 확인했다. 진입 화면, 탭, 공통 상태의 별도 회귀 시험도 실행했다. |

## 남은 증거

- `home`, `coverage`, `comparison`, `what_if`, `actual_event`, `my_design`, `plan_diff` 각각을 앱 안에서 시험해야 한다. 위젯 시험은 검증이 끝난 화면만 `MB03 observed <필수 ID> <화면>`으로 기록한다.
- 첫 화면 비교는 이 디렉터리의 `first-view.json`에 화면별로 기록한다. `initial_view`에 상황, 보장·금액, 차이, 질문의 노출 여부를 `situation`, `coverage`, `differences`, `questions`로 기록하고 실제 측정한 `position_error_dp`, `delta_e`를 함께 둔다. `<화면>-reference.png`와 `<화면>-capture.png`를 `reference_sha256`, `capture_sha256`로 대조한다. 허용된 접근성 변경은 근거와 함께 별도로 기록한다.
- `TalkBack.json`과 `VoiceOver.json`은 실제 단말에서의 실행 기록이다. `platform`, `reader`, `device`, `os_version`, `app_build`, `executed_at`과 `screens` 아래 각 화면의 발화 내용(`utterance`), 읽기 순서(`reading_order`), 활성화 결과(`activation_result`), 판정(`passed`)이 필요하다. 자동 검사는 기록의 구성을 확인한다. 실제 발화와 화면 비교의 정확성은 실행 자료로 검토해야 한다.
- 상태별 전체 화면 대조, 가격 미확인 상품 처리, 실제 APK 빌드도 별도 완료 기준으로 남는다. 이 시험은 해당 기준의 통과를 선언하지 않는다.
