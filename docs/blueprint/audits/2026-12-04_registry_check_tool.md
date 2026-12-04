# Audit 9 기관 원장 검사와 조사 근거 재생

`audit9-registry-check-tool` · 2026-12-04 · BLUEPRINT §7.1 · 09 P01·P02

기준 HEAD에서 [CI 원장 검사](../../../.github/workflows/ci.yml), `nonlife-mitsuisumitomo-kr`·`public-epost` 조인, T-DT-04의 두 원장 입력을 확인했다. 세 기관 원장에 `scope`를 추가했다. `included`는 보험사 53곳과 우체국보험 1곳이며 `excluded`는 공제·기타 15곳과 제외·과거 원장 49곳이다. T-DT-04가 두 원장에서 `scope=included`와 `in_denominator=true`를 함께 확인하도록 [작업 계약](../proposals/설계검토_결과/tasks.json)에 명시했다.

CI 명령은 세 기관 원장과 출처 75건, 접근 기록 112건, 감독당국 대조 57행, 원조사 66건의 행 수를 확인한다. 중복 ID·토큰, 해석할 수 없는 참조, 범위·어휘 불일치와 잘못된 HTTPS URL을 거부한다. 제외 기관의 미조회 홈페이지에 기록된 HTTP 링크 17개는 조사 당시 값으로 보존했다. [회귀 시험](../../../tools/tests/test_registry_check.py).

[조사 기록](../../../data/registry/survey_2026-10-09.csv)의 66개 응답 해시와 기관 연결을 최초 원장 커밋 `7c23ca44`에서 가져왔다. 해시는 모두 최초 기록과 일치한다. 해당 응답은 고유 해시 64개로 식별된다. [매핑 스크립트](../../../tools/registry_map.py)는 최초 기록과 후속 FISIS 대조를 조인해 기관 118행의 출처를 재생한다. 실제 응답 본문과 최초 명칭 파서는 확보하지 못했다. 저장소 추적 파일을 해시와 대조한 결과 본문 일치가 0건이었다.

## 검증

```sh
python3 -I tools/registry_check.py
python3 -I tools/registry_check.py --denominator
python3 -I tools/registry_check.py --mapping
python3 -m unittest discover -s tools/tests -p 'test_registry*.py' -v
```

- CI 명령을 로컬에서 실행했다. 두 과거 ID의 복원, 행 삭제, 비HTTPS URL, 토큰 중복, 범위 역전, 상태와 증거의 불일치를 임시 원장에서 거부했다. 행 삭제·비HTTPS URL·토큰 중복·범위 역전 네 변이는 기준 검사기에서 통과하고 갱신한 검사기에서 실패했다.
- 분모 명령은 우체국보험을 한 번 포함해 54개 ID를 출력했다. 매핑 명령은 기관 118곳의 `listed_in`과 일치했다. 새 `scope`를 제외한 기존 CSV 셀은 모두 기준 HEAD와 같다.
- 원장 회귀 107개가 통과했다. `--verify-originals`에 빈 디렉터리를 주었을 때 누락 66건을 보고했다. 합성 사본 시험은 해시 일치 시 통과하고 변조 시 실패했다.

Python `tools/tests`는 1,914개 중 1,908개 통과·6개 건너뜀, 실행기 검증 84개와 CI 검사기 21개는 모두 통과했다. Rust 워크스페이스 570개와 별도 삽입 순서·시나리오 API·온톨로지 실행기 시험 10개가 통과했다. Rust 워크스페이스의 선언된 시험 1개는 건너뛰었다. 형식·Clippy, 어휘, 설계 명세, 제품 목적 연결, 검증 표본·변이 및 온톨로지 검사도 통과했다. Compose 호스트 시험은 41개 중 40개 통과·1개 건너뜀이며 이 환경에 Docker Compose가 없어 실제 기동은 확인하지 못했다.

실제 응답 사본이 확보되면 SHA-256을 이름으로 둔 파일에 대해 `python3 -I tools/registry_check.py --verify-originals DIR`로 원본을 대조할 수 있다. 상품·특약·판매본 열거와 공시 확보율은 [09 대응표](../proposals/설계검토_결과/09_제품목적_대응표.md)의 P01·P02 완료 조건으로 남아 있다.
