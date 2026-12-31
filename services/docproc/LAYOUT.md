# T-DT-03 쪽별 복원 시험

기존 `--segments`는 텍스트 전용 v1 동작을 유지한다. `--layout /input/plan.json`은 별도 v2 경로를 선택한다. 같은 컨테이너에서 `--verify /input/result.json`으로 원본과 결과를 재대조한다. 실제 상품 관문과 운영 정확도 검증은 아직 남아 있다.

합성 입력의 예

```json
{
  "segments": [
    {"page_from": 1, "page_to": 2, "doc_role": "rider_terms", "seg_rule_ver": "anchors-1"}
  ],
  "pages": {
    "1": {"strategy": "auto", "order": "two_columns", "gutter_x": 300},
    "2": {"strategy": "text", "order": "hwp", "printed_page": "12",
          "table": {"x": [30, 100, 200], "y": [40, 60, 80], "spans": [[1, 1, 1, 2]]}}
  }
}
```

- 모든 구획의 물리 쪽을 한 번씩 지정한다. `auto`는 텍스트가 없는 쪽만 로컬 OCR로 넘긴다. `scan`은 OCR을 지정하고 `text`는 텍스트가 없으면 실패한다. 쪽마다 사용한 도구와 판을 기록한다. 스캔은 `quote_basis=ocr-transcription`으로 구분하고 지문 fp-0.1을 만들지 않는다.
- 좌표는 PDF 좌상단 기준 포인트다. 두 단은 명시한 경계를 따라 왼쪽부터 읽고 단을 가로지르는 줄은 거부한다. HWP 변환본은 가로 위치에 따른 단어 순서 후보를 0부터 시작하는 `reading_order`로 보존한다. 원문의 오기와 문자 순서, 정확 인용을 자동 교정하지 않는다.
- 표의 `x`와 `y`는 경계 좌표다. 병합은 1부터 시작하는 행·열, 행 수·열 수 순서로 명시한다. 한 셀에 온전히 포함된 줄에만 셀 좌표를 연결한다. 쪽 전체가 표가 아니거나 여러 열을 가로지르는 줄은 미확정 상태로 둔다.
- `boundary=confirmed`와 구획 시작·끝 줄의 UTF-8 SHA-256(`first_quote_sha256`, `last_quote_sha256`)이 모두 일치해야 경계 확정이 가능하다. OCR·미해결 문자·셀 불일치가 있으면 `realizes` 후보도 보류한다. 조항은 모두 `hold/extraction_uncertain`이며 자동 승인은 없다.
