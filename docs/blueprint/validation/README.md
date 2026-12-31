# V1 설계 검증 자료

**지위:** 설계 검증용 자료다. 인코딩·규칙·화면 값은 AI 1차 해석이며 검수하지 않았다. 서비스 데이터로 쓰지 않는다. 표본은 서비스 범위(전 보험사·전 상품·전 특약)를 줄이는 결정이 아니다(ADR-0013). 전체 대상의 수집 상태는 `data/registry/`가 추적한다.

| 파일 | 내용 |
|---|---|
| `samples.csv` | 표본 14개 파일: 출처 URL, 수집 시각, sha256, 형식, 다루는 구조 |
| `acquisition_log.md` | 수집 경로, 접속 결과, 확보하지 못한 것과 이유, 추출 품질 관찰 |
| `extracts/*.md` | 조항 원문 발췌(추출 텍스트 그대로, PDF 물리 쪽 표기) |
| `encoded/*.json` | 표본을 ClauseOccurrence·FieldAssertion·관계·규칙·PremiumObservation으로 넣은 결과(V1-b) |
| `GAP_REPORT.md` | 표현력 판정과 부족분 등록부(G01~G26), 설계 반영 내역, rule-0.2 후보 |
| `screen/*.json`, `SCREEN_BINDING.md` | 같은 자료를 내 설계 탭과 담보 상세 시트에 연결한 결과(V1-c) |
| `source_checks/*.json` | 보관본 재현 검사·현재 출처 변경 감지·다운로드 해시 대조 실행 기록 |
| `REVERIFY_87a19c5.md`, `REVERIFY_839ecdb.md` | 검사 보강의 재검증 결과와 그때 찾은 결함·수정·회귀 시험 |
| `REVERIFY_AUDIT1_STORAGE_DOCS.md` | BLUEPRINT의 R2 보존 완료·남은 조건·코드 목록 수정과 회귀 시험, 기존 R2 기록 대조 |
| `REVERIFY_AUDIT1_DEC_RECORDS.md` | BLUEPRINT §0.1의 DEC 결정 게이트 기록 정의와 결정 원장 §3의 세 기록·상태 등록, 회귀 시험과 프로젝트 검사 결과 |

실제 조항에서 만든 규칙은 `publication_state=fixture_only`로 고정된다. 공유 원본은 `packages/fixtures/rules/real/`에, 교보 암 주계약과 종신 재해사망·질병사망의 개정판은 `packages/rules-engine/tests/fixtures/real/`에 있다.

`encoded/*.json`의 `rules[].file`은 규칙의 출처를 가리킨다. 종신 사망 두 규칙은 `file`에 보장개시일 하한을 추가한 교체 파일을, `revision`에 계약자와 수익자의 고의를 구분하는 개정판을 기록한다. `tools/rule_fixture_catalog.py`는 `packages/rules-engine/fixtures/rules/replacements.json`에 고정된 원본·교체 경로와 해시를 대조한다. 문서 검증과 엔진 시험은 교체 파일에서 바뀐 조건이 `death_date >= coverage_start_date` 하나인지 확인한 뒤 이 조건을 개정판에 적용한다.

V1 종료의 담당·순서·필수 증거와 미재생성 6건 목록은 [Audit 2 V1 종료 결정](../../decisions/audit2-v1-gate-closure.md)을 따른다. 현재 관문은 미통과이며, 로컬 시험 통과와 DEC-D-02 기록만으로 재현·교차 검수 완료로 바꾸지 않는다.

## 검사

세 종류를 섞지 않는다.

| 검사 | 무엇을 보나 | 어디서 실행되나 |
|---|---|---|
| 내부 일관성 | 조항 인용이 지정한 문서·페이지의 인용 구간에 있는지, 필드 원문값·가격 금액이 근거 조항 구간 안에 있는지, 화면 금액이 선언한 출처와 같은지, 화면의 퍼센트·기간 숫자가 근거 문구에 있는지, 지급액 문구가 엔진 결과에서 생성된 것과 같은지, 가격 조건의 일치·불일치·원문 미기재 구분, 파생 가격의 `derivation_kind`·입력 금액·횟수·기간 단위·반올림 재계산과 "공시 예시에서 계산" 라벨(원문 직접 공시와 `table_derived`의 공시 예시 표시 금지, 관측 금액의 `table_derived` 금지), 상태값·참조, 교차 검수 없는 `accepted` 금지. 표본 SHA-256의 64자리 16진수·HTTPS 출처 URL 형식을 검사하며 해시 일치는 적힌 문자열끼리만 비교 | CI 매 푸시 (`validation_check.py`, `--selftest` 56종, `cargo test --test real_clauses` 변조 6종 포함, Python 단위 시험) |
| 보관본 재현 | 보존한 원본의 바이트 SHA-256, 인용 페이지 재추출, 스캔본 OCR 재실행, `samples.csv`에 고정한 파생 명세(해시·원본 연결·출력 파일 존재와 해시·명세 밖 출력 없음), 명세 출력 전부의 재생성 바이트 일치. 기록이 깨지면 `derived_record_invalid`, 재생성이 다르면 `derived_mismatch`(둘 다 실패), 비교 못 한 것이 있으면 `derived_unverified`(미검증) | 수동: `tools/verify_sources.py reproduce`. CI 아님(판정 로직의 단위 시험만 CI) |
| 현재 출처 변경 감지 | 원 URL의 현재 문서가 마지막 관측과 같은가. 바뀌면 새 원본으로 보존하고 검수 대기 | 수동: `tools/verify_sources.py detect`. CI 아님. GitHub `sources` 워크플로 detect 작업(수동). main 첫 실행(2026-10-09, run 38005507041)은 추출기를 찾지 못해 출처를 받기 전에 멈췄다(`pip --user` 설치를 `python3 -I`가 보지 못함, venv로 고침). 받지 못한 출처가 하나라도 있으면 종료 코드 1이며, 출처별 결과를 작업 요약에 쓴다. 워크플로 성공은 모든 출처를 받았다는 뜻이다 |

```bash
python3 tools/validation_check.py              # 내부 일관성
python3 tools/validation_check.py --selftest   # 변조마다 의도한 오류가 나는지
python3 -m unittest discover -s tools/tests    # 본문 해시 규칙, 보관 쓰기 충돌, 재현 판정 시험
cargo test --manifest-path packages/rules-engine/Cargo.toml --test real_clauses
python3 -I tools/verify_sources.py reproduce --raw file:///…/raw --derived file:///…/derived --ocr --report r.json
python3 -I tools/verify_sources.py detect --out DETECT_DIR --raw file:///…/raw --archive-new \
  --export-archived-baselines DETECT_DIR/archived_baselines.json --report d.json
```

원본은 공개 저장소에 넣지 않는다. 보관소는 Cloudflare R2 비공개 버킷이다(ADR-0015·0016, `infra/r2/`). 2026-10-09 원본과 파생 v2를 R2에 보존하고 다시 받아 대조했다(아래 기록). 사용자에게 비공개로 전달한 묶음은 별도 사본이다. `samples.csv`의 `cache_path`는 캐시 기준 상대 경로이고, 보관소 키는 `sha256`에서 정해진다.

`pdfplumber`는 PDF 인용을 재추출하는 `reproduce`에만 필수다. `detect`는 PDF 바이트를 해시로 비교하므로 `pdfplumber` 없이 실행할 수 있으며 보고서의 해당 도구 버전은 `null`로 기록된다. 회귀 시험은 `tools/tests/test_verify_sources.py`의 `CliDependencies`에 있다. 공통 진입점의 `pdftotext` 필수 검사는 유지한다. [Audit 1 수정 검증 기록](REVERIFY_AUDIT1_DETECT_DEPENDENCY.md)에 실행 결과와 환경 제약을 적었다.

`detect`는 [2026-10-10 조사](../../research/2026-10-10_source_survey/A_klia.md#6-접근-제한과-실패)에 `User-agent: *; Disallow: /`로 기록된 `pub.insure.or.kr`을 요청하지 않는다. 해당 호스트의 표본 2건은 분모·기준 해시를 유지하며 `fetch_failed`, `detail: robots_disallow: …`와 조사 근거를 기록하고 종료 코드 1을 낸다. 다운로드·새 원본 보존·성공 관측을 만들지 않으며, 다른 출처에서 이 호스트로 리다이렉트되어도 차단한다. 이는 조사에 근거한 보수적 보류이며 실시간 robots 검사나 전체 호스트 정책 검사를 뜻하지 않는다. 정책 해제는 근거 재검토가 필요하고 실행 옵션으로 우회할 수 없다. `reproduce`의 보관본 재현 범위와 과거 관측 기록은 그대로다. [Audit 2 수정·검증 근거](../audits/2026-10-26_detect_robots_disallowed.md).

`detect`의 최초 출처 URL은 HTTPS만 허용하며, 리다이렉트는 같은 scheme·host·유효 port에서만 허용한다(기본 포트 명시는 동일하게 취급). 다른 호스트·포트·프로토콜로의 이동은 다음 요청 전에 거부하며 HTTPS→HTTP도 포함한다. 성공 보고서와 새 보관 관측의 `url`·`final_url`은 실제 최종 응답 URL이고 `requested_url`은 입력 URL이다. 응답은 HTTP 200, 표본 형식에 맞는 MIME, 비어 있지 않은 본문과 PDF/HTML 시그니처를 검사한 뒤 저장한다. PDF는 공시 다운로드의 `application/octet-stream`·`binary/octet-stream`을 `%PDF-` 시그니처와 함께 허용한다. HTML은 앞 64 KiB에서 알려진 WAF·챌린지·로그인·접근 거부 신호를 검사한다. 기존 256 MiB 상한은 유지하며 선언 길이가 넘으면 본문을 읽지 않고, 실제 스트림이 넘으면 상한 + 1바이트에서 멈춘다. 거부된 응답은 `fetch_failed`·종료 1이고 `--archive-new`로도 캐시·원본·성공 관측을 쓰지 않는다. 이는 완전한 문서 파싱이나 모든 차단 페이지의 탐지를 보증하지 않는다. [Audit 2 로컬 검증 증거](../audits/2026-10-26_fetch_redirect_blockpage.md).

Audit 4에서는 `samples.csv`의 `sha256`이 정확히 64자리 ASCII 16진수인지, `url`이 호스트가 있고 자격증명·공백·제어문자·역슬래시가 없는 HTTPS URL인지 검사한다. `object_key`도 잘못된 해시를 저장소 조회 전에 거부한다. 최초 HTTP·FTP·file URL을 받지 않으며 HTTPS→HTTP 이동은 다음 요청 전에 차단한다. 로컬 보관소를 지정하는 `--raw file://…`는 출처 URL과 별개로 계속 지원한다. [수정·회귀 증거](../audits/2026-11-03_samples_csv_validation.md).

Audit 3에서는 표준 urllib가 다음 URL을 열기 전에 중간 30x 본문을 무제한 `read()`하는 경로도 제거했다. 301·302·303·307·308 본문은 읽지 않고 연결을 닫으며, URL 정규화·출처 제한·루프 제한은 유지한다. 최종 문서만 위의 256 MiB 검사를 거쳐 해시·다운로드·보관 대상이 된다. [기준 코드 실패 재현과 회귀 검증](../audits/2026-10-28_verify_sources_redirect_cap.md).

Audit 9에서는 MIME과 시그니처가 HTML 표본과 일치하는 응답도 앞 64 KiB에서 알려진 해외 접속 제한 문구를 검사한다. 검사 경계에서 멀티바이트 문자가 잘려도 그 앞의 완전한 문자는 디코딩한다. 서비스 중단 문구는 페이지 제목(`title`)과 최상위 제목(`h1`)에서 검사하며 링크, 탐색 메뉴, 바닥글의 공지는 제외한다. 차단·중단 응답은 `fetch_failed`와 `block_page` 상세 사유를 남기며 현재 해시 비교와 보관에서 제외한다. [회귀 증거](../audits/2026-12-01_detect_soft_block_saved_as_changed.md).

### HTML 본문 해시

동적 HTML은 받을 때마다 세션 ID 등으로 바이트가 달라진다. 받은 바이트는 매번 새 원본으로 보존한다. 바이트가 다르고 `content_sha256`이 같으면 `bytes_changed_content_same`으로 기록한다. 현재 규칙은 `html-visible-text-v3`다(`tools/html_content_hash.py`). 링크의 `sid`·`_t`·`_`·`ts`·`timestamp`는 사이트에 따라 문서 식별자일 수 있어 호스트별 목록(`HOST_VOLATILE_PARAMS`, 현재 KB손해보험의 `_t`)에서만 제거하고, `jsessionid`·`sessionid`·`phpsessid`는 모든 호스트에서 제거한다. Audit 9에서 받은 KB 응답 두 건은 바이트 SHA-256이 달랐고 v3 본문 해시는 같았다.

변경 감지를 이어서 실행할 때는 같은 `--out` 디렉터리를 사용한다. `detect`는 `.detect-state/baselines.sqlite3`에 표본 기준 지문과 마지막 관측의 바이트 SHA-256·본문 SHA-256·규칙을 기록한다. 기준 지문은 요청 URL·문서 형식·`samples.csv`의 바이트 해시·본문 해시·규칙에서 계산한다. 일반 감지, 보관 대기, 각 보관 대상은 같은 DB에서도 따로 비교한다. 보관 대상은 로컬 디렉터리 또는 S3 호환 엔드포인트·버킷·접두사로 구분한다. 이 구분 이전의 DB는 현재 기준으로 다시 시작한다. 유효한 저장 관측을 사용한 보고서에는 `baseline_source=last_observation`으로 표시한다.

수동 `sources` 워크플로는 `--keep-unarchived-changes-pending`과 `--archived-baselines`로 실행한다. 워크플로는 체크아웃의 `source_checks/archived_baselines.json`에서 현재 표본과 일치하는 보관 기준을 읽는다. 보관 기준은 보고서에 `baseline_source=archived_baselines`로 표시하며, 해당 표본에 보관 기준이 없으면 `baseline_source=samples.csv`를 사용한다. 보관 기준이 바뀌면 새 기준으로 비교한다. 새 문서 후보는 `changed` 및 `pending_private_archive`로 보고하며, 같은 변경을 다시 받아도 보관 기준을 갱신하지 않는다. 바이트 또는 같은 규칙의 본문 해시가 일치하는 관측은 캐시에 저장할 수 있다. 일부 출처가 실패해 종료 코드 1이더라도 작업 요약과 JSON 보고서 업로드 단계가 모두 성공한 뒤에만 해시 DB를 저장한다. 캐시는 브랜치와 두 입력 파일의 해시로 구분한다. [원본 보관 결정](../../decisions/ADR-0015-원본-보관소-S3.md).

비공개 보관 실행에서 `--raw`와 `--archive-new`에 `--export-archived-baselines PATH`를 추가하면 원본과 관측을 모두 저장한 표본의 기준 지문과 해시를 JSON으로 내보낸다. 내보낼 때 같은 보관 대상과 `--out` 디렉터리를 재사용하면 이번 실행에서 수집하지 못한 표본의 기존 기준도 유지한다. 원본과 보관 대상 주소는 비공개 실행 환경에 둔다. 검증 표본의 실제 비공개 보관소에서 내보낸 JSON을 검토해 `source_checks/archived_baselines.json`에 반영하면 다음 워크플로가 이 기준을 사용한다. 이 파일의 초기값 `{}`은 게시된 후속 보관 기준이 없음을 뜻한다.

v3는 HTML 파서로 따옴표 없는 링크 속성까지 읽고, 모든 요소의 `onclick` 전체를 보수적으로 보존한다. JavaScript 실행이나 파일명 추정 없이 다운로드 인수·계산식 변경을 감지하며, 핸들러 안의 세션 값·코드 변경도 `changed`가 될 수 있다. HTML 엔티티는 한 번 해제한다. v1·v2 기준선은 v3와 비교하지 않는다. [Audit 2 회귀·변경 감지 검증 증거](../audits/2026-10-27_content_hash_onclick_links.md).

`DATA_PIPELINE_CONTRACT` §3·§3.1의 적용 규칙은 [BLUEPRINT §4](../../BLUEPRINT.md#4-시스템-계층)의 절별 정정표를 따른다. 보호된 계약 원문에는 v1이 적혀 있다. `source_checks/2026-10-09_detect_current_sources.json`과 ADR-0015의 v1은 당시 실행과 채택 기록이다.

Audit 9에서 `samples.csv`의 HTML 표본 3건을 2026-10-09 R2 원본으로 다시 계산했다. 재실행에는 원본을 `objects/sha256/<aa>/<bb>/<sha256>` 구조로 제공한다. 도구는 원본의 바이트 SHA-256을 각 행과 대조하고 `content_sha256`·`content_hash_rule`을 함께 갱신한다. 원본이 없거나 해시가 다르면 CSV 갱신 전에 중단한다. [원본 사본 제공 결정](../../decisions/audit7-pipeline-contract-hash-rule.md) · [Audit 9 실행 증거](../../../tools/evidence/audit9-html-hash-v1-v2-baseline/README.md).

```bash
python3 -I tools/rebaseline_html_samples.py --raw-dir path/to/local/raw
```

### 검증 이력

문서 불일치 수정(Audit 1): `docs/BLUEPRINT.md` §11 "코드" 행(318행)을 2026-10-09 기준 단위·통합 테스트 39개 + 문서 시험(doctest) 3개로 나눠 적고, 재실행 근거인 `REVERIFY_87a19c5.md` §2에 연결했다. 두 커밋(87a19c5·839ecdb)의 `cargo test --workspace` 재실행 로그는 `docs/blueprint/validation/evidence/audit1_blueprint_test_count/`에 있다. `tools/tests/test_validation_test_counts.py`는 이제 합산값만 적은 행을 거부하며, 로그·REVERIFY·설계도의 39 + 3을 대조한다. [수정·검증 결과](REVERIFY_AUDIT1_BLUEPRINT_TEST_COUNT.md)에 회귀 시험과 재실행 결과를 적었다.

검사 기록 `source_checks/` (2026-10-09):

| 파일 | 검사 | 결과 |
|---|---|---|
| `2026-10-09_reproduce_local_archive_ocr.json` | 보관본 재현(임시 보관본, 파생 v2, OCR 29쪽 재실행) | reproduced 8, derived_unverified 6, derived_mismatch 0. 원본 해시·인용 위치는 14건 모두 맞음. 미검증은 재생성 도구가 저장소에 없는 파생물 때문([REVERIFY_839ecdb.md](REVERIFY_839ecdb.md)) |
| `2026-10-09_reproduce_s3_emulator.json` | 보관본 재현(S3 에뮬레이터 사본, OCR 미실행) | reproduced 8, derived_unverified 5, ocr_not_rerun 1 |
| `2026-10-09_archive_download_verify_s3_emulator.json` | 에뮬레이터에서 다시 받아 SHA-256 대조 | 14/14 바이트 일치 |
| `2026-10-09_archive_download_verify_bundle.json` | 비공개 전달 묶음을 풀어 SHA-256 대조 | 14/14 바이트 일치 |
| `2026-10-09_detect_current_sources.json` | 현재 출처 변경 감지(11:07Z) | unchanged_bytes 13, bytes_changed_content_same 1(KB 간병인 지원비용: 세션 ID·서버 표시만 다름) |

| `2026-10-09_r2_listing_raw.json` | R2 원본 버킷의 모든 키를 다시 받아 고정 목록과 대조(비용 한도 아래) | 58/58 바이트 일치 |
| `2026-10-09_r2_listing_derived_v2.json` | R2 파생 버킷 같은 대조 | 61/61 바이트 일치 |
| `2026-10-09_r2_verify_samples.json` | R2에서 표본 14건 원본 해시 대조 | 14/14 바이트 일치 |
| `2026-10-09_r2_reproduce_ocr.json` | R2 보관본 재현(OCR 29쪽 재실행, 고정 파생 명세 검증) | reproduced 8, derived_unverified 6, 불일치 0 |
| `2026-10-09_r2_budget_status.json` | 비용 한도 원장 상태(순번 10까지) | 작업 한도 안 |

R2 보존 절차와 차이는 `infra/r2/README.md`, 비용 한도는 `infra/r2/BUDGET.md`. 대조 기준은 Git에 고정한 키·해시 목록이다: `archive_listing_raw.json`(원본 16, 관측 42), `archive_listing_derived_v2.json`(파생 47, 파생 명세 14). 이 목록은 내용이 아니라 키와 SHA-256만 담는다.
