# 원본 보관소 (Cloudflare R2)

결정: ADR-0016(사용자 결정, 2026-10-09, BP-D-14의 보관소 제공자를 AWS S3에서 R2로 바꿈). 비용 제한: ADR-0017, [BUDGET.md](BUDGET.md). **이 저장소 도구의 R2 요청은 명시된 HTTPS R2 엔드포인트, 작업 파일(`--job`), 원장(입장·예약·정산)이 필요하다.** 이것은 이 도구로 하는 실행의 폭주 완화 장치이고, 계정 전체의 과금 상한이 아니다(BUDGET.md §0). 초기 운영은 지정 실행 환경 하나, 동시 실행 1개, 수동 실행이다(BUDGET.md §6). 계약: `docs/data/DATA_PIPELINE_CONTRACT.md` §3.1. AWS 배포 정의와 Python 보관 도구의 기본 AWS 분기는 폐기했다([이력](../s3/README.md)).

비밀키는 이 문서·Git·로그·대화에 쓰지 않는다. 계정 엔드포인트(계정 ID 포함)도 공개 저장소에 쓰지 않고 환경 변수 `ONJEON_S3_ENDPOINT`로만 넘긴다.

로컬 S3 에뮬레이터를 시험할 때는 `source_archive.py`, `verify_sources.py`, `r2_budget.py`의 하위 명령 앞에 `--emulator`를 지정한다. 이 옵션은 HTTP(S) `localhost`, `localhost.`, `127.0.0.1` 주소를 허용한다. HTTPS R2 호스트의 대문자와 DNS 말미 점은 SDK에 전달하기 전에 정규화하며, R2에는 `--job`이 필요하다.

## 1. 버킷

| 버킷 | 담는 것 | 키 |
|---|---|---|
| `onjeon-raw-sources` | 공시 PDF·HTML·보험료표 원본(받은 바이트 그대로)과 수집 관측 기록 | `objects/sha256/<aa>/<bb>/<sha256>`, `observations/<source_id>/<시각>_<해시앞16>.json` |
| `onjeon-derived-sources` | 원본에서 만든 추출·OCR 결과와 파생 명세 | `derived/<원본 sha256>/<종류>/<도구>@<버전>/<파일>`, `derived/<원본 sha256>/manifests/<명세 sha256>.json` |
| `onjeon-budget-ledger` | 비용 한도 입장·예약·정산·마감 기록과 체크포인트(한 번만 쓰는 기록) | 예약·정산 `ledger/v1/<순번 10자리>.json`, 입장 `admission/v1/<월>/<작업>/<실행>.json`, 마감 `closed/v1/<월>/<작업 또는 _global>.json`, 새 체크포인트 `checkpoint/v1/<직전 체크포인트 순번 10자리>.next.json` |

개인 계약·건강·가족력·DNA 자료는 이 버킷들에 넣지 않는다.

## 2. BP-D-14 규칙별 R2 대응

R2 S3 호환 API 문서(developers.cloudflare.com/r2/api/s3/api/, tokens, bucket-locks, data-location, 2026-10-09 확인) 기준이다.

| BP-D-14 규칙 | ADR-0015의 기존 AWS 설계 | R2에서 | 이 저장소의 대응 | 남는 차이 |
|---|---|---|---|---|
| 비공개 | 공개 접근 4종 차단 | 버킷은 기본 비공개. 공개는 r2.dev 주소나 사용자 도메인을 켤 때만 | 세 버킷 모두 공개 개발 URL 비활성, 사용자 도메인 없음(검토자가 API로 확인, 2026-10-09). 켜지 않는다 | S3 API로는 공개 설정을 확인할 수 없다(Cloudflare API로 확인) |
| 서울 리전 | 리전 고정 | 서울 없음. 위치 힌트 `apac`(아시아·태평양)는 최선 노력이고 보장이 아니다. 강제 관할은 EU·FedRAMP·US뿐 | 도구는 region `auto` | **BP-D-14의 서울 리전 조건은 R2에서 지킬 수 없다.** ADR-0016에 기록 |
| 원본·파생 분리 | 버킷 2개 | 같음 | 같음 | 없음 |
| 덮어쓰기 금지 | `If-None-Match` 없는 PutObject를 버킷 정책이 거부 | PutObject `If-None-Match` 지원. 버킷 정책 없음 | 도구의 모든 쓰기가 `If-None-Match: *`. 이미 있으면 바이트를 비교해 같으면 `already_present`, 다르면 `Conflict`로 중단 | 쓰기 권한이 있는 다른 도구는 덮어쓸 수 있다. 막으려면 버킷 잠금(§4) |
| 버전 관리 | 켬 | **미지원** | 없음 | 덮어쓰거나 지우면 되돌릴 수 없다. 버킷 잠금(§4)과 별도 사본으로 보완 |
| 저장 시 암호화 | SSE-S3 | 모든 객체를 자동 암호화. `x-amz-server-side-encryption` 헤더는 미지원 | 도구가 이 헤더를 생략한다 | 없음 |
| TLS만 | `aws:SecureTransport` 거부 | S3 API 엔드포인트가 HTTPS | 도구가 R2 엔드포인트의 http를 거부 | 없음 |
| 수집 주체 삭제 권한 없음 | 버킷 정책으로 삭제 거부 | 토큰 권한은 Admin 읽기·쓰기, Admin 읽기, Object 읽기·쓰기, Object 읽기 네 가지. Object 읽기·쓰기에서 삭제를 빼는 선택지가 문서에 없다 | 도구에 삭제 명령 없음 | 삭제 가능으로 간주한다. 막으려면 버킷 잠금(§4) |
| 검증 주체 읽기만 | 검증 역할 | Object 읽기 토큰, 버킷 지정 가능 | GitHub 재검증은 이 토큰만 쓴다 | 없음 |
| 무결성 | 업로드 SHA-256 체크섬 | SHA-256 체크섬 지원(COMPOSITE). 단일 업로드에서의 검사 동작은 첫 실행에서 확인 | 업로드 때 SHA-256을 보내고, 다시 받아 모든 키의 바이트 해시를 대조(`verify-copy`) | 없음 |
| Object Lock(O14) | 승인 전 미적용 | Object Lock 미지원. 대신 **버킷 잠금**: 접두어별 규칙으로 기간·날짜·무기한 동안 삭제·덮어쓰기 금지 | 승인 전 적용하지 않는다 | §4 |

## 3. 사용자가 할 설정

1. **버킷 공개 주소:** 세 버킷 모두 꺼져 있음(검토자가 Cloudflare API로 확인, 2026-10-09). 새 버킷을 만들면 같은 상태인지 Cloudflare API로 확인한다.
2. **API 토큰**(R2 → Manage API tokens). 버킷을 지정하고 만료일을 둔다. Admin 권한 토큰은 만들지 않는다(버킷 설정·잠금 변경·버킷 삭제가 가능해진다).
   - 수집 토큰: Object Read & Write, 버킷 `onjeon-raw-sources`, `onjeon-derived-sources`, `onjeon-budget-ledger`.
   - 검증 토큰: Object Read only, 버킷 `onjeon-raw-sources`, `onjeon-derived-sources`.
   - 원장 토큰(GitHub용, 초기 운영에서는 만들지 않음): Object Read & Write, 버킷 `onjeon-budget-ledger`만.
3. **이 Claude 환경에 등록**(세션 제목 표시줄의 환경 메뉴 → Edit → Network secrets, 없으면 환경 변수). 대화창에 붙여 넣지 않는다. 등록은 새 세션부터 적용된다.

   | 변수 | 값 |
   |---|---|
   | `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | 수집 토큰 |
   | `ONJEON_S3_ENDPOINT` | `https://<계정 ID>.r2.cloudflarestorage.com` |

   R2 엔드포인트를 쓰면 도구는 `R2_*` 변수만 읽는다(원장은 `R2_LEDGER_*`가 있으면 그것). 이 환경의 `AWS_*` 자리표시자로 대신하지 않는다.
4. **GitHub 재검증**(초기 운영에서는 하지 않는다. 지정 실행 환경은 하나다. 대량 자동 수집 관문 이후 결정): Secrets `ONJEON_S3_ENDPOINT`, `R2_VERIFIER_ACCESS_KEY_ID`·`R2_VERIFIER_SECRET_ACCESS_KEY`(검증 토큰), `R2_LEDGER_ACCESS_KEY_ID`·`R2_LEDGER_SECRET_ACCESS_KEY`(원장 토큰). Variables `ONJEON_RAW_BUCKET=onjeon-raw-sources`, `ONJEON_DERIVED_BUCKET=onjeon-derived-sources`. 워크플로는 main에 있어야 실행되고, 동시에 하나만 돈다.
5. **예산 알림**(권장): Billing → Billable Usage → Set Budget Alert. 이메일 알림일 뿐 과금을 막지 않는다.

## 4. 버킷 잠금 정책 초안 (O14, 승인 전 적용하지 않음)

버전 관리가 없으므로 덮어쓰기·삭제를 저장소 단에서 막는 수단은 버킷 잠금뿐이다. 무기한 잠금은 두지 않는다.

| 항목 | 후보 | 고려 |
|---|---|---|
| 대상 | 원본 버킷 `objects/`, `observations/`. 파생 버킷은 잠그지 않거나 짧게 | 파생은 다시 만들 수 있다. 원본은 다시 받을 수 없을 수 있다(동적 HTML·삭제된 공시) |
| 기간 | 기간 잠금(예: 객체 생성 후 N일). 기간과 근거는 승인 대상 | 기간 안에는 잘못 올린 객체도 못 지운다. 개인정보 혼입은 수집 단계에서 막는 것이 우선 |
| 해제 권한 | 규칙 변경은 Admin 권한 토큰이나 대시보드 계정만 가능 | 수집·검증 토큰에는 Admin 권한을 주지 않는다. 대시보드 계정 관리가 해제 권한이 된다 |

승인되면 결정 원장 O14를 닫고 ADR로 남긴 뒤 적용한다.

규칙안(접두어 6개, 기간 미정, 무기한 금지를 검사하는 `r2_budget.py lock-rules`)은 [checkpoint/LOCK_RULES.md](checkpoint/LOCK_RULES.md), [checkpoint/lock_rules.json](checkpoint/lock_rules.json). 적용하지 않았다.

## 5. 실행 (지정 실행 환경에서 수동으로, 한 번에 하나)

```bash
J=infra/r2/jobs/initial-119.json; L=docs/blueprint/validation/source_checks
# 업로드: 이미 있는 키는 HEAD로 저장 SHA-256만 비교하고 바이트를 보내지 않는다
python3 -I tools/source_archive.py --job "$J#upload" copy --src file://$PWD/raw     --dst s3://onjeon-raw-sources
python3 -I tools/source_archive.py --job "$J#upload" copy --src file://$PWD/derived --dst s3://onjeon-derived-sources
# 대조: Git에 고정한 키·해시 목록과 모든 키(원본 16, 관측 42, 파생 47, 파생 명세 14)
python3 -I tools/source_archive.py --job "$J" verify-copy --expected $L/archive_listing_raw.json        --dst s3://onjeon-raw-sources
python3 -I tools/source_archive.py --job "$J" verify-copy --expected $L/archive_listing_derived_v2.json --dst s3://onjeon-derived-sources
python3 -I tools/source_archive.py --job "$J" verify --raw s3://onjeon-raw-sources
python3 -I tools/verify_sources.py --job "$J" reproduce --raw s3://onjeon-raw-sources --derived s3://onjeon-derived-sources --ocr
python3 -I tools/r2_budget.py status --job "$J"     # 남은 한도
```

`checkpoint before running`으로 중단되면 지정 실행 환경에서 `python3 -I tools/r2_budget.py checkpoint --job "$J"`로 원장을 요약한 뒤 작업을 다시 실행한다. 체크포인트도 월별 입장과 비용 한도를 적용받는다. [체크포인트 절차와 O17 관문](checkpoint/README.md).

`verify-copy`는 고정 목록에 없는 키가 버킷에 있으면(유출·잘못 올린 객체) 보고하고 종료 코드 1로 실패한다. 의도적으로 허용할 때만 `--allow-extra`를 붙인다(보고서에는 계속 남는다).

종료 코드: 0 성공, 1 검사 실패, 3 쓰기 충돌(덮어쓰지 않음), 4 비용 한도 도달 또는 원장 검증 실패(요청 전 중단). 필요한 것: Python 3, `pip install "boto3>=1.35" pdfplumber==0.11.10`(boto3 1.35 미만은 조건부 쓰기를 보내지 못해 도구가 쓰기 전에 멈춘다), poppler-utils(`pdftotext`), OCR 재실행 시 tesseract(kor).

## 6. 검증한 것과 하지 않은 것 (2026-10-09)

| 항목 | 결과 |
|---|---|
| 업로드 | 원본 58키·파생 v2 61키 저장(비용 한도 구현 전, 원장 순번 1에 상한 추정으로 기록). 같은 업로드를 다시 실행하면 119키 모두 `already_present`, 덮어쓰기 없음 |
| 덮어쓰기 거부 | 기존 키에 다른 바이트로 조건부 쓰기 → R2가 412, 도구는 `Conflict`로 중단. 이후 대조에서 그 객체 바이트 그대로 |
| 저장 체크섬 | 원본 16개 모두 R2가 돌려준 SHA-256이 키와 같음 |
| 버킷 | 세 버킷 모두 저장 등급 Standard. 원본·파생 위치 APAC, 원장 ENAM(Cloudflare API). 위치는 힌트이고 보장이 아니다 |
| 비용 한도 아래 대조(원장 순번 2~9) | 원본 목록 58/58, 파생 목록 61/61 바이트 일치, 표본 14건 해시 일치, 보관본 재현(OCR 재실행) reproduced 8·derived_unverified 6·불일치 0. 기록: `docs/blueprint/validation/source_checks/2026-10-09_r2_*` |
| 비용 한도 동작(에뮬레이터, 1358edf 기준. 입장·마감은 e7d38dd에서 추가되어 S3 스텁으로 시험) | 작업 한도 소진 시 예약 단계에서 중단, 원장 접근 불가 시 중단, 동시 10개 실행 중 남은 한도만큼만 실행(초과 없음), 목록 밖 키·다른 바이트·다른 연산 거부. 시험 `tools/tests/test_r2_budget.py` |
| status 실행 정산 실패(순번 10) | 실행 종류 한도(Class A 4)가 정산 기록에 모자라 정산을 못 했고, 예약 전체가 사용으로 남았다. 실행 종류마다 원장 기록 비용을 검사하도록 고침. 그 예약은 되돌리지 않았다 |
| 공개 주소(r2.dev, 사용자 도메인) | 세 버킷 모두 공개 개발 URL 비활성, 사용자 도메인 없음(검토자가 Cloudflare API로 확인). 이 세션의 연결 도구로는 조회할 수 없었다 |
| 토큰의 버킷 범위·삭제 권한 | 확인하지 않음. 새 원장 버킷에도 접근됐으므로 두 버킷 한정이 아니다. 삭제 가능으로 간주 |
