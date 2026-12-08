# 설계 불변식·시험 대응표

[BLUEPRINT §8](../BLUEPRINT.md#8-설계-불변식)의 모든 불변식에 대해 과제와 필수 시험 ID를 대응한다. 각 행의 `과제/시험` 쌍을 모두 충족해야 한다. 시험 동작과 수락 기준의 정본은 [tasks.json](proposals/설계검토_결과/tasks.json)이다.

| 불변식 | 과제/필수 시험 ID |
| --- | --- |
| I1 | `T-TW-02/unknown-is-preserved` |
| I2 | `T-TW-02/evaluation-provenance` |
| I3 | `T-TW-02/loaded-rules-immutable` |
| I4 | `T-TW-02/integer-krw-and-rounding` |
| I5 | `T-TW-02/operator-and-type-validation` |
| I6 | `T-AP-02/evidence-chain-contract`, `T-MB-02/screen-evidence-chain` |
| I7 | `T-CT-05/premium-storage-evidence-required` |
| I8 | `T-KN-09/premium-basis-not-mixed` |
| I9 | `T-TW-05/plan-diff-includes-losses`, `T-MB-04/plan-diff-displays-losses` |
| I10 | `T-CT-06/no-paid-ranking-inputs`, `T-AP-07/comparison-independent-of-paid-fields`, `T-AP-09/need-independent-of-paid-fields` |
| I11 | `T-PS-04/private-data-does-not-leak` |
| I12 | `T-CT-05/public-personal-storage-isolation` |
| I13 | `T-KN-05/source-instructions-are-data` |
| I14 | `T-KN-06/review-disagreement-holds` |
| I15 | `T-CT-06/release-copy-phrase-lint`, `T-OP-07/released-surfaces-no-review-claims` |
| I16 | `T-KN-07/release-frozen-members`, `T-KN-07/release-referenced-nodes-frozen`, `T-KN-07/release-usage-restriction-separate`, `T-OP-05/rollback-manifest-swap` |
| I17 | `T-AP-04/coverage-copy-requires-denominator`, `T-AP-04/coverage-denominator-basis-independent` |
| I18 | `T-TW-02/evaluation-deterministic` |

T-OP-08의 `invariant-tests-all-verified`는 누락·중복 행, 미등록 과제 및 해당 과제의 `required_test_ids`·`tests` 불일치를 입력 오류로 처리한다. 각 행에 소유 과제의 병합·검토 증거와 성공 실행 기록이 필요하다. [증거 등록 방법](../../tools/release_readiness/README.md#invariant-evidence).

온톨로지에는 이름 공간이 둘이다. 설계 검증 스크립트 `docs/blueprint/proposals/온톨로지/검증/ontology_check.py`의 자체 시험은 `ONTO-I1`~`ONTO-I7`을 사용한다. 정식 크레이트 `packages/ontology`의 골든 시험(`packages/ontology/tests/releases.rs`, `tests/golden/reference_results.txt`)은 크레이트 안에서 `I1`~`I7`로 적혀 있으나, 이는 크레이트 지역 라벨이며 BLUEPRINT §8의 I1~I18과 다른 이름 공간이다. 문서에서 크레이트 시험을 인용할 때는 `packages/ontology` 경로와 필수 시험 ID(`release-future-supersedes-frozen` 등)를 함께 적는다. 설계 검증의 픽스처 기록은 그 검증에서 인용하며, I16의 실제 서비스 릴리스와 롤백 실행 기록도 별도로 요구한다.

[Audit 9 회귀 증거](audits/2026-12-08_plan_invariants_unowned.md).
