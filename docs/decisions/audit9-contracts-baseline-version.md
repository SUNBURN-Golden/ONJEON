# Audit 9 결정 — 첫 공유 계약 호환 기준판

`contracts-0.1.0`의 대상은 어휘 1.6.0 변경을 포함한 main 커밋 `0d45a936b10b914f5f661078c54cb666ea0f2b9d`이다. 이 커밋의 Rust 크레이트, 생성 클라이언트, 계약 레지스트리와 잠금 파일은 모두 계약 버전 0.1.0을 사용한다. 이후 계약 변경은 이 기준판부터 버전 규칙을 적용한다.

## 결정 근거

- 어휘 1.6.0 직전 커밋 `57f14e70`과 병합 커밋 `5e06eb54`에서 계약 버전은 모두 0.1.0이었다. 구조 비교는 비호환 변경 13건을 검출하고 종료 코드 1을 반환했다. 그중 11개 필드가 문자열에서 enum으로 바뀌었고, 오류 응답 픽스처의 `error_class`도 `"V"`에서 `"validation"`으로 바뀌었다. 변경 전 형식을 읽는 소비자와의 호환성은 보장할 수 없다. [두 커밋과 기준판의 픽스처 및 구조 비교](../../tools/evidence/audit9-contracts-baseline-version/wire-diff.log)
- 2026-12-06의 첫 결정은 0.2.0 상향이었다. 이 경우 작업 공간 루트의 `Cargo.lock`도 함께 갱신해야 `cargo test --all --locked`가 실행된다. 루트 잠금 파일은 이 노드의 수정 범위 밖이다. 로컬 전체 이력에 계약 태그가 없고 Rust 매니페스트가 `publish = false`인 점을 근거로, 같은 날 가역 결정을 수정해 기존 main의 계약을 첫 기준판으로 선택했다. 과거 0.1.0 산출물의 배포나 변경 전 형식을 사용하는 소비자가 확인되면 0.2.0 상향과 마이그레이션 범위를 다시 검토한다.

구조 비교를 재현하려면 저장소 루트에서 두 커밋의 계약 입력을 꺼낸다. 마지막 명령의 예상 종료 코드는 1이다.

```bash
for rev in 57f14e70 5e06eb54; do
  mkdir -p "target/audit9-round2/$rev"
  git archive "$rev:packages/schemas" Cargo.toml json vocabulary.json | tar -xf - -C "target/audit9-round2/$rev"
done
python3 -I packages/schemas/codegen/compat.py --prev target/audit9-round2/57f14e70 --new target/audit9-round2/5e06eb54
```

## 적용과 검증

1. 감독자가 위 main 커밋에 `contracts-0.1.0` 태그를 게시한다. `git rev-parse 'refs/tags/contracts-0.1.0^{commit}'`의 결과가 위 SHA와 일치해야 한다.
2. 태그를 가져올 수 있는 후속 커밋에서 CI가 `ONJ_REQUIRE_BASELINE=1 ONJ_COMPAT_ALL_CLIENTS=1 bash packages/schemas/codegen/check_compat.sh --latest`를 실행한다. 검사는 HEAD보다 앞선 조상의 태그를 고른다. 기준 태그가 없으면 종료 코드 2로 실패한다. 비호환 변경에는 0.x 버전의 minor 상향이 필요하다.
3. 실제 저장소 이력을 복제한 로컬 시험에서 태그가 없을 때의 종료 코드 2와 지정한 SHA에 태그를 붙인 뒤의 종료 코드 0을 확인했다. Rust·Dart는 문서 12종을 읽었고 TypeScript는 같은 문서의 타입을 검사했다. [엄격 모드 실행 로그](../../tools/evidence/audit9-contracts-baseline-version/strict-fixture.log) · [계약 빌드 및 시험 기록](../../packages/schemas/codegen/evidence/EVIDENCE.md)

## PR #786 게시 상태

PR 커밋 `e670a6fd966c8dddb5bd8e1f1979ec8bd4421bf3`의 `rules-engine` 작업은 세 언어 빌드를 통과한 뒤 이전 계약 태그를 찾지 못해 종료 코드 2로 실패했다. 원격 기준판을 선택한 성공 실행은 아직 확인 대기다. [실패한 CI 작업 146081618075](https://github.com/SUNBURN-Golden/ONJEON/actions/runs/47649361340/job/146081618075)

CI의 푸시 트리거는 브랜치로 한정되어 있다. 감독자는 아래 명령으로 결정된 커밋에 태그를 게시한 뒤 실패한 작업을 다시 실행한다.

```sh
git push origin 0d45a936b10b914f5f661078c54cb666ea0f2b9d:refs/tags/contracts-0.1.0 &&
  gh run rerun 47649361340 --failed
```

재실행한 `rules-engine` 작업이 성공하고 호환 검사 로그에 아래 두 줄이 나오면 그 작업의 URL을 이 절에 기록해 게시 검증을 마친다.

```text
== structural diff against contracts-0.1.0 (0d45a936b10b914f5f661078c54cb666ea0f2b9d)
compatible with contracts-0.1.0
```
