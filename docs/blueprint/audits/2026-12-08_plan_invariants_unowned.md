# Audit 9 불변식의 과제·시험·증거 연결

| 지적 | 변경 및 재현 |
| --- | --- |
| I6 필수 시험 ID 누락 | T-AP-02의 `evidence-chain-contract`와 T-MB-02의 `screen-evidence-chain`을 등록했다. P14는 두 시험과 실제 화면에서 원문 좌표까지의 기록을 요구한다. |
| I10 광고비·수수료 입력 검사에 명시적 담당 없음 | T-CT-06의 `no-paid-ranking-inputs`가 기존 `check_leak.py`의 규칙과 변이 검사를 소유한다. 비교·필요성 경로의 유료 입력 변이를 포함했고, T-AP-07·T-AP-09는 실제 비교 결과·순서와 판단 이유의 입력 독립성을 시험한다. |
| I15 공개 웹 하위 경로에만 린트 | 공통 `check_release_copy.py`가 웹·모바일·표시용 API의 소스 및 표시 자원을 훑는다. 공개 경로 그룹 밖 웹 문구, 모바일 접근성 이름과 번역 자원, API 표시 문구 변이를 검출했다. T-OP-07은 실제 렌더링·동적 응답·배포 문구를 확인한다. |
| I16 롤백 스크립트 쓰기 권한 없음 | T-OP-05에 `tools/drills/rollback.sh` 허용·산출·충돌 경로를 등록했다. 합성 리허설에서 포인터를 원자 교체하고 manifest·규칙·원문의 손상 변이를 각각 거부했다. 열린 독자의 이전 포인터, 두 릴리스의 내용과 사용 제한 유지도 확인했다. T-OP-05의 후보 서비스 롤백 실행 증거는 별도다. |
| 온톨로지 I1~I7 충돌 | 설계 검증 스크립트의 자체 시험을 `ONTO-I1`~`ONTO-I7`로 바꾸고 결과를 현재 엔진으로 재생성했다. 정식 크레이트 `packages/ontology`의 골든 시험은 크레이트 지역 라벨 `I1`~`I7`을 유지하며, 문서에서는 `packages/ontology` 경로·시험 ID로 한정해 BLUEPRINT §8과 구분한다. 질문 11/11, 제약 자체 시험 15/15, 릴리스·문서 시험 25/25, 금액 표시·비교 10/10을 확인했다. [온톨로지 결과](../proposals/온톨로지/검증/결과.txt) |
| 불변식 추적 누락 | [시험 대응표](../INVARIANT_TESTS.md)의 I1~I18을 T-OP-08 `invariant-tests-all-verified`에서 확인한다. 행 누락·중복, 잘못된 과제, `required_test_ids`와 `tests` 등록 누락, 로그 실패·중복·다른 과제 로그, 미병합 과제와 합성 증거 변이를 시험했다. |

로컬 재현 명령

```sh
python3 -I tools/ci/check_leak.py
python3 -I tools/ci/check_leak.py --selftest
python3 -I tools/ci/check_release_copy.py
python3 -I tools/ci/check_release_copy.py --selftest
bash tools/drills/rollback.sh
python3 -I -m unittest discover -s tools/ci/tests -v
python3 -I -m unittest discover -s tools/tests -p test_release_readiness.py -v
python3 -I docs/blueprint/proposals/설계검토_결과/검증/spec_check.py
python3 -I tools/release_readiness/check.py --json
```

정적 묶음 검사에서 기계 47/47·존재 72/72가 통과했다. 부트스트랩 엄격 경로 검사(`check_bootstrap.py --strict-paths`)는 `BOOT-PATH` 발견 0건으로 통과했다(#800에서 롤백·서킷 브레이커 스크립트와 API 계약 실행기 경로 결함을 수정한 뒤의 상태다). 출시 판정은 09 행 20개·기능 64개·불변식 18개 모두 open으로 종료 코드 1을 반환했다. 이 감리의 결과는 과제·시험 계약과 로컬 회귀 증거다. 서비스 실행 증거 등록과 제품 완료는 09 및 T-OP-08에서 판정한다. 재현 명령과 전체 시험 결과는 [Audit 9 계획 불변식 증거](../../../tools/evidence/audit9-plan-invariants-unowned/README.md)에 있다.
