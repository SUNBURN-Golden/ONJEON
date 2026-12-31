# ONJEON 온전

**소비자의 알 권리를 위한 보험 앱.** 내가 산 보장, 받지 못하는 조건, 상품 간 차이를 소비자가 직접 이해하고 판단하게 합니다.

보험 데이터·지식 기반과 이를 사용하는 첫 소비자 응용(모바일 앱·공개 웹)의 개발 저장소다. 첫 출시의 목표는 대상 보험사와 우체국보험의 전 상품·특약·과거 판매본 공시를 수집·관리·라벨링해 상품·계약 디지털 트윈과 소비자 화면까지 연결하는 것이다. 지식 기반은 내부 전용이며 대상 범위는 [ADR-0018](docs/decisions/ADR-0018-보험-데이터-지식-기반의-정체성과-범위.md)을 따른다.

현재 규칙 엔진·공유 스키마와 함께 [공시 수집 크롤러](tools/crawler/), [Flutter 앱 골격](apps/mobile/README.md), [시나리오 계산 어댑터](services/scenario-api/README.md)가 있으며 픽스처 시험이 있다. 어댑터는 프로세스 내부에서 트윈을 실행하며 HTTP 라우팅은 미완료다. 전 상품 공시 확보와 트윈·소비자 화면의 연결은 미완료이고 공개 웹 `/coverage`도 개발 대기다. 구현 현황은 [BLUEPRINT §11](docs/BLUEPRINT.md#11-현재-위치), 첫 출시 완료 판정은 [09_제품목적_대응표](docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md)의 완료 증거를 따른다.

**구현의 단일 기준은 [`docs/BLUEPRINT.md`](docs/BLUEPRINT.md)다.** 목적(정보 비대칭 해소), 범위, 계층, 공유 어휘, 설계 불변식, 구현 순서와 관문을 고정한다. [ADR-0011](docs/decisions/ADR-0011-설계도-채택과-문서-위계.md)에서 채택했다.

## 문서·데이터·개발 도구

| 경로 | 내용 |
|---|---|
| `docs/BLUEPRINT.md` | **설계도. 단일 기준** |
| `docs/PRINCIPLES.md` | 불변 원칙 10개와 PR 체크리스트 |
| `docs/masterplan/ONJEON_Masterplan_v0.3.md` | 제1부(제품·UX·아키텍처) + 제2부(수집·라벨링·검증) |
| `docs/masterplan/ONJEON_Masterplan_v0.4_제3부_구현계획.md` | 제3부의 앱·사이트 구현 계획, 일정, 위험. §48.2의 로컬 MinIO는 후보 이력이다. 현행 로컬 SeaweedFS와 공시 보관소는 [BLUEPRINT §7.2](docs/BLUEPRINT.md#72-방식)를 따른다 |
| `docs/review/2026-10-08_Masterplan_v0.3_평가.md` | v0.3 평가와 보완 권고 |
| `docs/design/README.md` | 선택된 무드 원본, 네 화면 견본, 상태별 UX/UI 구현 기준 |
| `docs/design/화면_조작_설계서.md` | 내 설계 탭 화면·조작 상세 부록(시안 실측 치수·색, 조작, 보장·불이익 비교 모델). 화면 동작·문구는 CONSUMER_FLOW_SPEC, 상태 어휘는 [BLUEPRINT §6](docs/BLUEPRINT.md#6-공유-어휘-enum-레지스트리)을 따른다 |
| `docs/masterplan/가격_수집_명세.md` | PREMIUM_DATA_CONTRACT의 가격 수집 상세 부록(조건·특약 라인·가격 분모·검증·지표). §1 저장 원칙과 §15.2 조건 누락 수락 기준은 I7 및 [시스템 계약 §8.1](docs/blueprint/SYSTEM_CONTRACT.md#81-가격-수집-명세-정정)으로 대체한다 |
| `docs/data/DATA_PIPELINE_CONTRACT.md` | 수집·분모·라벨·변경 전파·검증·릴리스 실행 계약. §3·§3.1의 HTML 본문 해시 규칙은 [BLUEPRINT §4](docs/BLUEPRINT.md#4-시스템-계층)를 따른다 |
| `docs/decisions/` | ADR 0001 스택, 0002 픽스처 우선, 0003 엔진 단일 구현, 0004 대상 범위, 0005 PDF 가져오기, 0006 AI 검수, 0007 단일 완성 출시, 0008 첫 출시 범위, 0009 원구상 복원과 화면·데이터 계약, 0010 선택 화면과 공개 가격, 0011 설계도 채택, 0012 설계도 실행계약과 구현 추적, 0013 전체 대상 목록 우선, 0014 V1 검증 결과의 설계 반영, 0015 원본 보관소 S3, 0016 원본 보관소 R2, 0017 R2 비용 제한, 0018 보험 데이터·지식 기반의 정체성과 범위, 0019 제품 완료와 작업 계약 한정 채택, 0020 작업 단계와 V1 관문 정합화, 0021 첫 출시 최소 접근성, 0022 제품 완료 범위 P20 확장, 0023 제품 완료 증거의 출처, 0024 원시 가격 보존과 비교 자격. ADR 원문 링크는 [BLUEPRINT §11 색인](docs/BLUEPRINT.md#11-현재-위치)에 있다. `DEC-*.md`의 원문·상태·조건은 [결정 색인](docs/decisions/README.md)에 있다(게이트 `DEC-D-xx`·`DEC-Oxx`, 정본 변경 기록 `DEC-CANON-*`, 묶음 상태 `DEC-BUNDLE-STATUS`) |
| `docs/blueprint/VOCABULARY.md` | 상태 어휘 생성 문서(정본 `packages/schemas/vocabulary.json`, `tools/vocab_check.py --write`로 생성, 직접 수정 금지) |
| `docs/blueprint/validation/` | V1 설계 검증 자료: 표본 목록·수집 기록·발췌·인코딩·GAP 보고·화면 연결·검사 실행 기록. 서비스 데이터가 아니다. 안내: `docs/blueprint/validation/README.md` |
| `docs/blueprint/proposals/설계검토_결과/` | 설계 검토 결과 01 코드설계 · 02 구현계약 · 03 작업명세 · 04 자동개발명세 · 05 VM 실행 준비 · 06 검토사항 점검 · 07 수정 대응표 · 08 요구 추적표 · 09 제품 목적 대응표. ADR-0019로 09는 제품 완료 증거 기준, `tasks.json`은 데몬 작업 소스·개별 수락 기준으로 BLUEPRINT 하위에 한정 채택했다. `daemon_rules.json`은 실행 기준만 유지하며 묶음의 나머지(01~08, 온톨로지 제안, U-01~U-04, A-01)·common_done_criteria와 공통 PR 기준 채택은 제외한다. 자동 개발 입력 `tasks.json`·`daemon_rules.json`, 재검토 요청과 검증 기록도 같은 디렉터리에 있다(안내: 디렉터리의 `README.md`) |
| `data/registry/` | 수집 대상 기관의 1차 근거 목록·접근 결과·미확보 사유. ADR-0018 범위와 출처별 초기 상품·특약·문서 후보를 추적한다. 상품·특약·판매본 전체 분모 열거는 미완료다([README](data/registry/README.md)) |
| `data/manifests/` | T-DT-08 교보라이프플래닛 공시 목록 [오프라인 재생과 합성 예시](data/manifests/README.md) |
| `packages/schemas/` | 공유 상태 어휘 정본, JSON Schema·OpenAPI 계약, Rust·TypeScript·Dart 타입 생성. [계약 패키지 안내](packages/schemas/README.md) |
| `infra/compose/` | 합성 픽스처용 로컬 Compose 환경. 공개·개인 영역의 PostgreSQL DB와 S3 호환 객체 저장소를 분리한다. [기동·시험 안내](infra/compose/README.md) |
| `infra/r2/` | 현재 원본·파생 보관소인 Cloudflare R2의 작업 명세·비용 정책·체크포인트. ADR-0016이 S3 선택을 대체했고 비용 제한은 ADR-0017을 따른다([README](infra/r2/README.md)) |
| `infra/s3/` | ADR-0016으로 폐기된 AWS 공시 보관소 경로의 이력. 미배포 CloudFormation 템플릿과 실행 예제를 삭제했다([폐기 안내](infra/s3/README.md)) |
| `tools/` | [수집 도구](tools/crawler/)·[원본 보관](tools/source_archive.py)·[R2 비용 검사](tools/r2_budget.py)·[원장 정규화](tools/registry_normalize.py)·문서 정합성 검사와 [회귀 시험](tools/tests/). 자동 개발 도구는 아래 `tools/daemon/` 안내를 따른다 |
| `tools/daemon/` | T-OP-00 모의 전이·검증 코어와 T-OP-09 실행기 검증 도구. 개발 도구의 검증은 상주 데몬 가동 승인이나 출시 완료 증거가 아니다([README](tools/daemon/README.md)) |

문서 간 우선순위와 사용자 결정의 적용은 [BLUEPRINT §0.1 문서 위계](docs/BLUEPRINT.md#01-문서-위계)를 따른다.

가족력·개인정보는 ADR-0009, 공개 가격·화면은 ADR-0010, 설계도와 세부 계약은 ADR-0011·0012를 따른다. 가족력 선택 입력을 유지하고 상담·포털·실견적은 비활성이다. 화면 이미지는 `docs/design/`에 보관하며 실제 상품·지급 계산 결과가 아니다.

최신: [소비자 화면 설계](docs/design/CONSUMER_FLOW_SPEC.md) · [가격 데이터 수집 명세](docs/data/PREMIUM_DATA_CONTRACT.md) · ADR-0010. 공개 가격 수집·표시·예산 비교는 첫 출시 범위이며 개인 실견적 연계와 구분한다. 가격 열 대외 공개 표시는 D-18(O10) 외부 검토 담당 지정 뒤이다([DEC-D-18](docs/decisions/DEC-D-18.md), 범위 축소 아님). 동일 조건·묶음 규칙(O04)은 [DEC-O04](docs/decisions/DEC-O04.md)로 기록됐다.

세부 구현 계약: [시스템·데이터·수락 계약](docs/blueprint/SYSTEM_CONTRACT.md) · [요구사항 26개와 수락 사례](docs/blueprint/REQUIREMENTS.md) · [결정 원장](docs/blueprint/DECISIONS.md). 단일 진입점은 계속 `docs/BLUEPRINT.md`다(ADR-0012). [ADR-0019](docs/decisions/ADR-0019-제품-완료와-작업-계약-한정-채택.md)의 09·[tasks.json](docs/blueprint/proposals/설계검토_결과/tasks.json)은 그 하위의 제품 완료·작업 계약이며 상위 계약을 우선한다.

감리 후속: 준태님의 기존 R2 토큰 유지·사용 결정(2026-10-13, 2026-11-02, 2026-11-10 재확인)을 [DEC-D-04](docs/decisions/DEC-D-04.md)와 [위험 수용 기록](docs/blueprint/audits/2026-11-10_d04_token_risk_acceptance.md)에 반영했다. D-04 폐기·재발급 차단은 제거했고 기존 토큰은 ONJEON box secrets env에서만 읽는다. O14·O17·D-02·O19·ADR-0017과 다른 관문은 유지한다.

## 로컬 시험

CI는 Rust `1.98.1`을 명시한다. 아래 명령은 저장소 루트의 같은 셸에서
실행한다. 전역 Rust 기본값이 없어도 plain `cargo`가 같은 도구 체인을 쓰도록
작업 트리 경로에만 rustup 재정의를 등록한다. 이 설정은 다른 작업 트리에
적용되지 않는다. 규칙 엔진과 온톨로지 실행기의 `rust-toolchain.toml`은 각
디렉터리와 하위 디렉터리에서 실행하는 명령에 적용된다. 저장소 루트에서 실행할
때는 아래 재정의를 사용한다. `cargo --version`에서 `cargo 1.98.1`이 표시되는지 확인한다.
Cargo 캐시와 빌드 산출물, Python 가상 환경은 각 작업 트리의 `target/`에 둔다. `CARGO_TARGET_DIR`를
명시하면 공용 캐시에서 다른 작업 트리의 경로가 포함된 시험 바이너리를 재사용하는 실패를 피할 수 있다.
표준 시험은 게시 증거를 다시 실행해 대조한다. CI와 같이 `tools/ci/evidence-python-version.txt`의
Python 버전을 `python3`로 사용하고 `tools/ci/requirements-evidence.txt`의 의존성을 설치한다.

```sh
rustup toolchain install 1.98.1 --profile minimal --component rustfmt --component clippy
rustup override set --path "$PWD" 1.98.1
cargo --version
export CARGO_HOME="$PWD/target/cargo-home"
export CARGO_TARGET_DIR="$PWD/target/workspace"
python3 -m venv target/test-venv
target/test-venv/bin/python -m pip install -r tools/ci/requirements-evidence.txt
cargo fetch --locked
cargo fetch --manifest-path packages/rules-engine/order-tests/Cargo.toml --locked
cargo fetch --manifest-path services/scenario-api/Cargo.toml --locked
cargo fetch --manifest-path services/knowledge/premium/Cargo.toml --locked
(cd docs/blueprint/proposals/온톨로지/검증/runner && cargo fetch --locked)
target/test-venv/bin/python -m unittest discover -s tools/tests -v
target/test-venv/bin/python -m unittest discover -s tools/daemon/runner_verify/tests -v
cargo test --all --locked --offline
cargo test --manifest-path packages/rules-engine/order-tests/Cargo.toml --locked --offline --target-dir target/order-tests
cargo test --manifest-path services/scenario-api/Cargo.toml --locked --offline --target-dir target/scenario-api
cargo test --manifest-path services/knowledge/premium/Cargo.toml --locked --offline --target-dir target/premium
cargo test --manifest-path docs/blueprint/proposals/온톨로지/검증/runner/Cargo.toml --locked --offline --target-dir target/ontology
```

Python 시험은 `cargo build --locked`로 온톨로지 실행기를 빌드하며, 첫 실행에
캐시가 비어 있으면 Cargo가 잠금 파일의 의존성을 내려받는다. 이미 빌드한 실행기는
`ONJEON_ONTOLOGY_RUNNER`에 경로를 지정해 사용할 수 있다.
오프라인으로 Python 시험을 실행하려면 위 실행기 디렉터리의 `cargo fetch --locked`를
미리 실행하고 `CARGO_NET_OFFLINE=true`를 지정한다. 의존성을 가져올 때와 시험할 때
같은 `CARGO_HOME`을 사용한다. 이미 의존성을 받은 Cargo 캐시가 있으면 위
`CARGO_HOME`에 그 경로를 지정할 수 있다. Rust 오프라인 시험도 각 작업 공간의
사전 준비가 필요하다.

재정의는 rustup의 로컬 설정이며 Git에 포함되지 않는다. 새 작업 트리에서는
위 준비를 반복한다. 해제하려면 저장소 루트에서
`rustup override unset --path "$PWD"`를 실행한다.

코드 CI는 [Compose 스모크 시험](infra/compose/README.md#시험), 기관 원장 검사
`python3 -I tools/registry_check.py`, Rust·TypeScript·Dart 계약 빌드와 태그 호환 검사도 실행한다.
`python3 -I tools/ci/check_ci_contract.py`는 PR 트리거, PR 기준 어휘 추가 전용 비교,
`ONJ_REQUIRE_TOOLCHAINS=1`의 Node·Dart 계약 빌드, `infra/compose/tests`와 실행기 시험 배선을
검사하고 단계 제거·조건부 실행을 거부한다. 어휘 검사 `python3 tools/vocab_check.py`는 Git 이력의 고정 기준판을 사용한다. Git 이력 준비와
CI의 변경 전 기준판 비교는 [계약 패키지 안내](packages/schemas/README.md#버전과-호환-검사-02-5)를 따른다.
계약 검사의 설치 버전과 재현 명령은 [Audit 8 CI 검증 기록](docs/blueprint/audits/2026-11-30_ci_missing_jobs.md)에 있다.
