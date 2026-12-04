# 기존 R2 토큰 사용 (D-04)

준태님(소유자)이 2026-11-02 14:13 KST에 기존 R2 토큰 사용 위험을 수용해 **D-04가 충족됐다**. 기존 R2 토큰을 폐기·재발급 없이 지정 실행 환경인 ONJEON box secrets env에서만 읽어 사용한다. 토큰 값의 출력·로그 및 문서·저장소·봉투 기록을 금지한다. 원장·청구 이상이나 무단 접근 징후가 보이면 수집을 멈추고 소유자에게 보고한다. [DEC-2026-11-02-owner-rulings](../../../docs/decisions/DEC-2026-11-02-owner-rulings.md).

ADR-0017 비용 제한과 O14 잠금 승인, O17 대량 자동 수집 관문을 적용한다. [실제 R2 검증 기록](VERIFICATION.md)의 `token-scope-no-admin` 실패는 당시 계정 전체 범위 자격으로 측정한 결과다.

## O17에서 범위 제한 토큰을 별도 승인한 경우 (소유자 절차)

1. Cloudflare 대시보드 → R2 → Manage API tokens.
2. 토큰마다 **버킷을 지정하고 만료일을 둔다.** Admin 권한 토큰은 만들지 않는다(버킷 설정·잠금 변경·삭제가 가능해진다).

| 토큰 | 권한 | 버킷 | 쓰는 곳 |
|---|---|---|---|
| 수집 | Object Read & Write | `onjeon-raw-sources`, `onjeon-derived-sources` | 지정 실행 환경 하나 |
| 원장 | Object Read & Write | `onjeon-budget-ledger` | 같은 환경(`R2_LEDGER_*`) |
| 검증 | Object Read only | `onjeon-raw-sources`, `onjeon-derived-sources` | 재검증 |

3. 값은 환경의 Network secrets에만 넣는다(세션 시작 때 적용). 대화창에 붙여 넣지 않는다.
4. 노출됐던 토큰은 새 토큰으로 `VERIFICATION.md`의 A·B를 마친 뒤 폐기한다(폐기를 먼저 하면 검증 전에 접근을 잃는다). 폐기 여부는 소유자의 결정이다.
5. 기록: 토큰 ID(비밀 아님)·버킷 범위·만료일·발급일을 `real_r2_record.json`의 `token_scope_record`에 적는다. 키 값은 적지 않는다.

## 만료와 회전

- 만료일은 필수다. 기본은 짧게 두고(값은 소유자가 정한다), 만료 전에 같은 절차로 교체한다.
- 의심되는 노출이 있거나 원장·청구 이상이 보이면 수집을 멈추고 소유자가 재검토한다.

## 이 저장소가 하는 확인

- 도구는 R2 엔드포인트에서 `R2_*` 변수만 읽고(원장은 `R2_LEDGER_*`), 삭제 명령이 없고, 허용 연산이 Get·Head·Put·List뿐이다.
- 토큰의 실제 범위(다른 버킷 접근, 삭제 가능 여부)는 도구가 확인하지 못한다. `VERIFICATION.md` C가 새 토큰으로 범위 밖 요청이 거부되는지 확인한다.
