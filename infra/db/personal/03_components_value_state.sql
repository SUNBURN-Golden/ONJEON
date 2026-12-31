-- 계약 스냅샷 구성의 가입금액도 value_state와 묶는다(I1). 금액을 읽지 못한 상태는 숫자로 저장하지 않고
-- 공백이 아닌 unknown_reason을 남긴다.
-- 근거: packages/schemas/json/contract_snapshot.schema.json,
--       packages/schemas/src/checks.rs의 chk_contract_component_amount_matches_value_state.
-- 이 파일은 01~02를 적용한 DB와 새 설치(apply.sh) 모두에 적용한다. 01_schema.sql은 고치지 않는다.

-- 어휘 도메인 (정본: packages/schemas/vocabulary.json; infra/db/public/tests/test_vocab_sync.py가 대조)
CREATE DOMAIN vocab_value_state AS text CHECK (VALUE IN ('observed', 'derived', 'not_found', 'unreadable', 'conflicting', 'not_applicable', 'not_disclosed'));

-- JSON 목록의 각 원소가 object이고, 지정한 키가 어휘 도메인 값인지 확인한다(잘못된 값이면 도메인 위반으로 거부).
-- 가입금액을 모르는 상태(value_state가 observed/derived가 아님)는 숫자로 저장하지 않고 이유를 남긴다(I1).
-- JSON null은 SQL NULL이 되어 도메인 캐스트를 통과하므로, 어휘 값이 실제 문자열인지 먼저 확인한다.
CREATE OR REPLACE FUNCTION personal.components_valid(c jsonb) RETURNS boolean LANGUAGE plpgsql IMMUTABLE AS $$
DECLARE e jsonb;
BEGIN
  IF jsonb_typeof(c) <> 'array' THEN RETURN false; END IF;
  FOR e IN SELECT value FROM jsonb_array_elements(c) LOOP
    IF jsonb_typeof(e) <> 'object' OR NOT (e ?& ARRAY['cov_ref', 'value_state', 'fact_source', 'confirm_party', 'as_of']) THEN RETURN false; END IF;
    IF (e ->> 'fact_source') IS NULL OR (e ->> 'confirm_party') IS NULL OR (e ->> 'value_state') IS NULL THEN RETURN false; END IF;
    PERFORM (e ->> 'fact_source')::vocab_fact_source, (e ->> 'confirm_party')::vocab_confirm_party,
            (e ->> 'value_state')::vocab_value_state;
    IF (e ->> 'value_state') IN ('observed', 'derived') THEN
      IF NOT (e ? 'insured_amount_krw')
         OR jsonb_typeof(e -> 'insured_amount_krw') <> 'number'
         OR (e ->> 'insured_amount_krw')::numeric < 0
         OR (e ->> 'insured_amount_krw')::numeric <> trunc((e ->> 'insured_amount_krw')::numeric) THEN RETURN false; END IF;
      IF e ? 'unknown_reason' THEN RETURN false; END IF;
    ELSE
      IF (e ? 'insured_amount_krw') AND (e -> 'insured_amount_krw') <> 'null'::jsonb THEN RETURN false; END IF;
      IF NOT (e ? 'unknown_reason')
         OR jsonb_typeof(e -> 'unknown_reason') <> 'string'
         OR btrim(e ->> 'unknown_reason', E' 	
') = '' THEN RETURN false; END IF;
    END IF;
  END LOOP;
  RETURN true;
END $$;

-- 업그레이드 안전장치: 기존 스키마의 components_valid는 value_state를 요구하지 않았으므로,
-- 기존 행이 새 함수를 만족하지 못할 수 있다. 새 함수를 적용한 뒤 위반 행 수를 먼저 알리고 거부한다
-- (contract_snapshot은 append_only가 아니므로 업그레이드 전에 해당 행을 바로잡을 수 있다).
DO $$
DECLARE invalid_rows bigint;
BEGIN
    SELECT count(*) INTO invalid_rows
      FROM personal.contract_snapshot
     WHERE NOT personal.components_valid(components);
    IF invalid_rows > 0 THEN
        RAISE EXCEPTION '03_components_value_state: % existing personal.contract_snapshot row(s) have components without a valid value_state/insured_amount_krw/unknown_reason combination; correct them before upgrading', invalid_rows
          USING ERRCODE = '23514', CONSTRAINT = 'contract_snapshot_components_check';
    END IF;
END $$;
