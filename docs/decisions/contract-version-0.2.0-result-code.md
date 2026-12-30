# 계약 버전 0.2.0: ScenarioResult.result_code

main `cae60ccbe1f2d68b22726af4dcdcd3a87904fbdd`(#784)은 `ScenarioResult`에 선택 필드 `result_code`를 추가했다. 이 필드는 `required`에 없고, 필수 날짜 계산이 지원 범위를 벗어나면 `ONJ-TW-U-011`을 싣는다.

`packages/schemas/README.md`의 버전 규칙과 `02_구현계약` §5는 선택 필드 추가를 호환 변경으로 분류한다. 호환 검사는 그대로 두고, 계약 버전을 0.1.0에서 0.2.0으로 올린다. 0.x에서 minor 상향은 깨지는 변경에도 쓰이지만, 이번 변경은 선택 필드 추가이므로 minor 상향으로 기록한다.

기준 태그는 `contracts-0.1.0`(`b5d57700876f8283aea7abb9e9c3ddeedbfe99ca`)을 유지한다. 버전 상향마다 새 `contracts-*` 태그를 게시해야 한다는 규정은 기준판 결정과 스키마 README에 없다. `contracts-0.2.0` 태그는 만들지 않는다.

함께 맞춘 값:

- `packages/schemas/Cargo.toml`의 패키지 버전
- `errors.json`, `events/index.json`, `analytics-events.json`의 `contracts_version`
- 생성된 TypeScript `package.json`과 Dart `pubspec.yaml`
- 루트 `Cargo.lock`, `services/scenario-api/Cargo.lock`, `apps/mobile/pubspec.lock`의 `onjeon-contracts` / `onjeon_contracts` 버전
