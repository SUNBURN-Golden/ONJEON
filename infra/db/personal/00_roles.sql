-- 개인 영역 DB 역할. 공개 영역과 같은 네 이름을 쓰되(클러스터가 같을 때 중복 없이 재사용), 이 DB에서 권한을 갖는 것은 personal뿐이다.
-- 같은 이름의 역할이 이미 있으면 속성을 확인한 뒤에만 재사용한다: 기대한 속성과 다르면 조용히 재사용하지 않고 크게 실패한다(공개 영역 00_roles.sql과 같은 검사).
-- 비밀값·비밀번호는 이 파일에 없다.
DO $$
DECLARE r text; a record; bad text;
BEGIN
  FOREACH r IN ARRAY ARRAY['data_writer', 'knowledge_writer', 'criteria_writer', 'personal'] LOOP
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
      EXECUTE format('CREATE ROLE %I NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS', r);
    ELSE
      SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, rolreplication, rolbypassrls INTO a FROM pg_roles WHERE rolname = r;
      bad := concat_ws(', ',
        CASE WHEN a.rolcanlogin THEN 'LOGIN' END,
        CASE WHEN a.rolsuper THEN 'SUPERUSER' END,
        CASE WHEN a.rolcreatedb THEN 'CREATEDB' END,
        CASE WHEN a.rolcreaterole THEN 'CREATEROLE' END,
        CASE WHEN a.rolreplication THEN 'REPLICATION' END,
        CASE WHEN a.rolbypassrls THEN 'BYPASSRLS' END);
      IF bad <> '' THEN
        RAISE EXCEPTION '00_roles: role % already exists with unsafe attribute(s): %; refusing to reuse it (expected NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS)', r, bad;
      END IF;
    END IF;
  END LOOP;
END $$;
