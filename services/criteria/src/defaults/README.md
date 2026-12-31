# 기본 필요액·참고 통계 후보 적재 (T-KN-13)

`onjeon_criteria::defaults::load_dir(candidates, archive)`는 후보와 원본을 한 번에 대조한다.
판 하나라도 실패하면 전체 적재가 실패한다. 저장된 모든 후보는 `applied=false`이고
`for_service()`는 비어 있다. D-08의 서비스 적용 승인은 T-KN-14에서 별도로 다룬다.
`display()`는 검토용으로 “참고 통계” 표지만 만들며, `effective()`는 사용자 가정을 우선한다.
둘 다 없으면 `None`을 반환한다.

## 적재 자료

- 후보는 [파일 계약](default-file.schema.json)에 맞춰
  `data/criteria/defaults/candidates/<slug>.json`에 둔다.
  `def:<slug>`별 적용 대상과 상황, 갱신 주기, 기록 시각이 필요하다.
  판마다 적용 기간, 값, 근거, 수신한 공공 통계의 `raw:sha256:<64>`와
  `evidence_kind=public_statistic`을 명시한다. 기본 필요액(`needed_amount`)은
  원 단위 금액과 기간이 필수다. 정정은 직전 판을 가리키는 새 판과 정정 사유로 남긴다.
- 원본은 git 추적 범위 밖 `var/criteria-defaults/raw-assets/`에 보존한다.
  `manifest.json`의 `assets` 배열에 출처당 수신 기록을 정확히 하나 둔다.
  필드는 `ref`, `origin=pipeline`, `url`(HTTPS), `retrieved_at`(RFC 3339),
  `http_status=200`, `content_type`, `byte_length`, `agency`, `statistic_table`,
  `reference_year`다. 해당 응답의 전체 바이트를 `<SHA-256>.raw`로 보관한다.
  빈 응답, 크기·해시 불일치, 일반 파일을 대신한 심볼릭 링크를 거부한다.
- 전달 자료는 `origin=pipeline`만 허용한다. 적재기는 원본과 해시의 일치를 검사한다.
  공식 기관의 진위, 통계의 해석과 적용 적절성은 따로 검토해야 한다.

## 검증

합성 자료로 제품 크레이트를 시험한다. 임시 파일은 시험이 끝나면 지운다.

```sh
cargo test --locked --offline -p onjeon-criteria defaults
```

실자료 납품은 다음 명령으로 검사한다. 후보 판이 없거나 보존 원본이 누락되면 실패한다.

```sh
cargo run --locked --offline -p onjeon-criteria --bin verify_defaults
```
