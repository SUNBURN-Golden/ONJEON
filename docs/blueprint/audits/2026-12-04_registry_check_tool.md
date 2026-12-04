# Audit 9 기관 원장 검사와 조사 근거 재생

`audit9-registry-check-tool` · 2026-12-04 · BLUEPRINT §7.1 · 09 P01·P02

기준 HEAD에서 [CI 원장 검사](../../../.github/workflows/ci.yml), `nonlife-mitsuisumitomo-kr`·`public-epost` 조인, T-DT-04의 두 원장 입력을 확인했다. 세 기관 원장에 `scope`를 추가했다. `included`는 보험사 53곳과 우체국보험 1곳이며 `excluded`는 공제·기타 15곳과 제외·과거 원장 49곳이다. T-DT-04가 두 원장에서 `scope=included`와 `in_denominator=true`를 함께 확인하도록 [작업 계약](../proposals/설계검토_결과/tasks.json)에 명시했다.

CI 명령은 세 기관 원장과 출처 75건, 접근 기록 112건, 감독당국 대조 57행, 원조사 66건의 행 수를 확인한다. 중복 ID·토큰, 해석할 수 없는 참조, 범위·어휘 불일치와 잘못된 HTTPS URL을 거부한다. 제외 기관의 미조회 홈페이지에 기록된 HTTP 링크 17개는 조사 당시 값으로 보존했다. [회귀 시험](../../../tools/tests/test_registry_check.py).

[조사 기록](../../../data/registry/survey_2026-10-09.csv)의 66개 응답 해시와 기관 연결을 최초 원장 커밋 `7c23ca44`에서 가져왔다. 해시는 모두 최초 기록과 일치한다. 해당 응답은 고유 해시 64개로 식별된다. [매핑 스크립트](../../../tools/registry_map.py)는 최초 기록과 후속 FISIS 대조를 조인해 기관 118행의 출처를 재생한다. 첫 수정 시점에 실제 응답 본문과 최초 명칭 파서를 확보하지 못했다. 당시 저장소 추적 파일을 해시와 대조한 결과 본문 일치가 0건이었다.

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

## 1차 재검토

- **원조사 복원 미완료.** 재검토 시작 시 고유 해시 64개를 로컬 Git 객체 저장소의 블롭 8,384개와 작업 트리 파일에서 찾았으나 일치한 사본이 없었다. 기록된 R2 원본 키 목록에도 이 해시가 없다. 이후 공개 보관소의 캡처를 대조하여 최초 SHA-256과 일치하는 응답 13건을 복원했다. 모두 탐색·접근 확인 응답이다. 현재 KLIA 회원사 페이지에서 기록된 기관 24곳을 파싱했으며 그 응답 해시는 2026-10-09 기록과 달랐다. 기존 조사 해시와 시각을 보존했다. [복원 목록](../../../data/registry/survey_2026-10-09_recovered.csv) · [R2 원본 키 목록](../validation/source_checks/2026-10-09_r2_listing_raw.json) · [KLIA 회원사 안내](https://www.klia.or.kr/klia/company/member/list.do)
- `--mapping-from-originals DIR`에 목록 HTML에서 기관명을 파싱하고 기관 ID에 연결하는 경로를 추가했다. `institution_ids`는 파싱 결과 대조에 사용한다. 합성 HTML의 우체국보험 이름을 바꾸고 응답 해시와 출처 기록을 함께 갱신해도 파싱 결과에서 우체국보험 누락과 추가 기관 연결을 탐지했다. 복원 경로 `data/registry/originals`에 대해 `--verify-originals`와 `--mapping-from-originals` 모두 누락 53건을 보고하며 종료 코드 1을 반환했다. 53건에는 목록 HTML 10건이 포함된다. CI 기본 명령은 복원 목록의 13개 파일이 최초 해시와 일치하는지 검증한다. [원본 대조와 매핑 코드](../../../tools/registry_map.py) · [회귀 시험](../../../tools/tests/test_registry_check.py)
- 목록 출처가 없는 시드 외 기관과 모든 무근거 분모 행을 거부한다. 우체국보험의 KIDI 연결을 조사 기록과 원장에서 동시에 지워도 실패한다. 공제·기타와 제외·과거 원장에도 발행기관별 증거 등급을 검증한다. 기준 분모에는 54개 ID와 `public-epost` 한 건이 있다. [원장 검사](../../../tools/registry_check.py)
- 공시 링크의 `https://%zz/`와 잘못된 퍼센트 이스케이프, 호스트, 포트를 거부한다. 유효한 퍼센트 이스케이프와 IPv6 포트 표기는 회귀 시험에서 통과했다. [HTTPS 형식 검사](../../../tools/source_metadata.py) · [검증 표본 회귀 시험](../../../tools/tests/test_samples_csv_validation.py)

로컬 재실행에서 원장 회귀 111개가 통과했다. 전체 `tools/tests`는 1,918개 중 1,912개 통과·6개 건너뜀이다. 실행기 검증 84개와 CI 도구 21개는 모두 통과했다. Rust 시험은 워크스페이스 570개와 별도 작업 공간 10개가 통과했고 워크스페이스 시험 1개를 건너뛰었다. 어휘, 검증 표본·변이, 설계 명세, 온톨로지, 형식·Clippy 검사도 통과했다. Compose 호스트 시험은 41개 중 40개 통과·1개 건너뜀이다. Docker Compose가 없는 환경에서 실제 기동 시험은 수행하지 못했다.
