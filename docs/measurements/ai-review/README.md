# 검수 파일럿 실측 대조

T-OP-03은 D-02 등록 전까지 시작 보류다. 이 폴더에는 실측값과 D-19 임계값이 없다. [오프라인 집계기](../../../tools/task_tests/T-OP-03/report.py)는 이미 측정하고 감리한 기록만 읽는다. 공급자에 요청을 보내지 않는다.

- [S1 실제 기록](../../gates/s1/real/README.md)과 같은 방식으로 `docs/release-readiness/evidence/T-OP-03/audit.json`이 이 폴더의 `manifest.json`을 해시로 고정한다. 파일럿 ID는 `run_id`, 관측 구간은 `started_at`과 `completed_at`이다. `access_sha256`과 `reviews_sha256`은 각각 D-02 접근 기록 `access.json`과 실제 검수 목록 `reviews.json`의 해시다.
- 각 검수는 `pilot_id`, 고유한 `run_id`, `product_id`, 시작·종료 시각(`started_at`, `finished_at`)과 원본·조항·주장 해시를 기록한다. 작성·승인·레드팀의 C-19 호출 기록에는 재시도도 순서대로 포함한다. 제공자 응답 자체 대신 호출별 증빙 해시를 쓴다. 추출 결과와 독립 재추출 결과의 해시가 다르면 불일치이며 해당 검수는 보류여야 한다.
- `python3 -I tools/task_tests/T-OP-03/report.py --summarize`는 검증된 기록에서만 집계 JSON을 출력한다. 전체 관측 시간과 검수 건수, 고유 상품 수, 시도별 비용 합계와 지연 합계·최소·최대, 재추출 불일치 건수와 분모, 보류 건수를 남긴다. 겹치는 실행도 같은 관측 시간을 한 번만 센다.
- `python3 -I tools/task_test_coverage.py --task T-OP-03`은 별도 보관한 `report.json`이 다시 계산한 값과 정확히 같은지 확인한다. 기록이 없거나 집계에 임의 기준값이 추가되면 실패한다. 임계값은 실측 후 정책 소유자가 결정한다.
