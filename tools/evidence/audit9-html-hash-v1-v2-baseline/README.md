# Audit 9 HTML 표본 본문 해시 갱신

2026-12-04, `audit9-html-hash-v1-v2-baseline` 작업 트리. 실행 시점의 본문 해시 규칙은 `html-visible-text-v3`였다. BLUEPRINT §4는 이 버전이 보호된 `DATA_PIPELINE_CONTRACT` §3·§3.1에 우선한다고 명시한다. `tasks.json`의 T-DT-05와 작업 명세에도 v3를 적용했다. 보호 계약의 두 행을 직접 정정하려면 해당 경로의 편집 권한이 필요하다. [본문 해시 코드](../../html_content_hash.py) · [BLUEPRINT §4](../../../docs/BLUEPRINT.md#4-시스템-계층).

## R2 원본 대조

`initial-119.json#verify`로 입장·예약한 뒤 고정 원본 키 3개를 조회했다. 예약 순번은 15, 정산 순번은 16이다. 원장과 원본 요청은 합계 27회였다. 각 객체의 길이와 바이트 SHA-256을 표본 목록 및 고정 원본 목록과 대조했다. 로컬 사본에 `python3 -I tools/rebaseline_html_samples.py --raw-dir <raw>`를 실행했다. [원본 사본 제공 결정](../../../docs/decisions/audit7-pipeline-contract-hash-rule.md).

| 표본 | 바이트 | v3 본문 SHA-256 |
|---|---:|---|
| `klia_pub_cancer_compare` | 389915 | `4901d642ea2caf9a587bb1cbbdaf2ff0432c92d37334a15aded2b5efe2ac733a` |
| `klia_pub_cancer_criteria` | 12375 | `b403228297d794e37ff1e0664b6ec4997897c5f7471e88e5b99ce37765676093` |
| `kb_caregiver_cost_html` | 48559 | `b7f283445efd006f81769d794d5d755b96e106d3a4c89974e379175380c9180b` |

CSV의 14행을 필드별로 대조해 HTML 3행의 `content_sha256`과 `content_hash_rule`만 바뀌었음을 확인했다. 같은 사본에 갱신 도구를 다시 실행했을 때 기준값과 CSV 바이트가 일치했다.

## KB 실응답 대조

동일 URL을 두 번 조회했다. 두 바이트 SHA-256은 각각 `54acae942875ee5d813813e45cea7bd2f2b321b4f198e7b920f29fc7e7c33eb3`, `449239050c1a4720851cda713ff7e2585c932c703a70c26503e3687233de47b8`이었다. 두 v3 본문 해시는 모두 `a3af14f38cd9cf39ca96121b106afb0943a0afdda49668578a1a7fd40ef1b9c5`였다.

- 2026-10-09 고정 표본과 비교한 두 응답은 모두 `changed`였다. 정규화 결과에 링크 경로와 표시 텍스트 차이가 있었다.
- 첫 실응답을 임시 비교 기준으로 두고 둘째 실응답을 `detect`로 재생했다. v3 기준으로 `bytes_changed_content_same`이 나왔다. 임시 기준의 버전 표기만 v1으로 바꾸면 `changed`가 나와 버전 불일치 증상을 재현했다.

## 회귀 시험

`ONJEON_ARCHIVE_RAW=<raw> python3 -m unittest discover -s tools/tests -p test_audit7_pipeline_contract_hash_rule.py -v` 7건 통과. 고정 키·본문 기준값·T-DT-05 문구를 확인했다. R2 사본으로 3건을 다시 계산하고, KB의 동일 바이트, 두 바이트 변형의 동일 본문, 가격 변경을 검증했다. [회귀 시험](../../tests/test_audit7_pipeline_contract_hash_rule.py).

| 프로젝트 검사 | 결과 |
|---|---|
| Python `tools/tests` 전체 | 1,909건 중 1,901건 통과, 8건 건너뜀. 이 노드의 원본 사본 필요 시험 2건은 위 별도 실행에서 통과했다. |
| Python `tools/daemon/runner_verify/tests` 전체 | 84건 통과 |
| Rust `cargo test --all --locked --offline` | 570건 통과, 1건 무시 |
| Rust 독립 시험 | 엔진 JSON 삽입 순서 2건, 시나리오 API 4건, 온톨로지 실행기 4건 통과 |
| 문서·데이터 정합성 | 설계 명세 검사 119건, 검증 자료 변조 시험 40건, 결정 색인·BLUEPRINT 수치·제품목적 대응·기관 원장 검사 통과 |

P02·P03 완료 판정은 문서 종류별 실제 확보율, R2 관측 목록 대조, 변경 감지부터 영향 재처리까지의 실행 기록과 공개 화면 증거를 요구한다. [09 제품목적 대응표](../../../docs/blueprint/proposals/설계검토_결과/09_제품목적_대응표.md).
