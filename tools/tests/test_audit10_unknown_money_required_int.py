"""audit10-unknown-money-required-int: unknown amounts stay NULL/absent, not a number.

Finding: ``premium_observation.schema.json`` and ``contract_snapshot.schema.json``
required a numeric amount even when ``value_state`` was ``not_found``/``unreadable``/
``conflicting``. The shared schemas and ``checks.rs`` now accept NULL/absent amounts
for unknown states, and the DB enforces the same rule.

Review fix pinned here: the DB change must not be edited into the already-applied
``01_schema.sql`` base files. ``infra/db/README.md`` says changes go out as a new
numbered migration, and ``public/test.sh`` uses ``01_schema.sql`` as the *previous*
schema for its upgrade test. These tests keep the base files frozen, the new
migrations wired into ``apply.sh``, and the upgrade test starting from the old schema.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DB = ROOT / "infra" / "db"
PUBLIC = DB / "public"
PERSONAL = DB / "personal"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class FrozenBaseSchemas(unittest.TestCase):
    def test_public_base_schema_is_still_the_pre_change_schema(self):
        base = read(PUBLIC / "01_schema.sql")
        self.assertRegex(base, r"raw_amount\s+bigint NOT NULL")
        self.assertNotIn("chk_premium_amount_matches_value_state", base)
        self.assertNotIn("chk_premium_unknown_reason_matches_value_state", base)
        self.assertNotIn("unknown_reason", base)

    def test_personal_base_schema_is_still_the_pre_change_schema(self):
        base = read(PERSONAL / "01_schema.sql")
        self.assertNotIn("vocab_value_state", base)
        # The old function required a numeric amount for every component.
        self.assertIn("insured_amount_krw", base)
        self.assertNotIn("unknown_reason", base)


class PublicAmountMigration(unittest.TestCase):
    def test_migration_makes_the_amount_nullable_and_ties_it_to_value_state(self):
        sql = read(PUBLIC / "05_premium_unknown_amount.sql")
        self.assertIn("ADD COLUMN unknown_reason text", sql)
        self.assertIn("ALTER COLUMN raw_amount DROP NOT NULL", sql)
        self.assertIn("chk_premium_amount_matches_value_state", sql)
        self.assertIn("chk_premium_unknown_reason_matches_value_state", sql)
        self.assertIn("(value_state IN ('observed', 'derived')) = (raw_amount IS NOT NULL)", sql)
        self.assertIn("unknown_reason ~ '[^[:space:]]'", sql)

    def test_migration_clears_numeric_unknown_amounts_without_stranding_rows(self):
        sql = read(PUBLIC / "05_premium_unknown_amount.sql")
        self.assertIn("DISABLE TRIGGER append_only", sql)
        self.assertIn("SET raw_amount = NULL", sql)
        self.assertIn("ENABLE TRIGGER append_only", sql)
        self.assertIn("value_state NOT IN ('observed', 'derived')", sql)
        self.assertLess(sql.index("SET raw_amount = NULL"), sql.index("ADD CONSTRAINT chk_premium_amount_matches_value_state"))
        self.assertLess(sql.index("ENABLE TRIGGER append_only"), sql.index("ADD CONSTRAINT chk_premium_amount_matches_value_state"))


class PersonalAmountMigration(unittest.TestCase):
    def test_migration_adds_the_domain_and_replaces_the_component_validator(self):
        sql = read(PERSONAL / "03_components_value_state.sql")
        self.assertIn("CREATE DOMAIN vocab_value_state", sql)
        self.assertIn("CREATE OR REPLACE FUNCTION personal.components_valid", sql)
        self.assertIn("(e ->> 'value_state') IS NULL", sql)
        self.assertIn("(e ->> 'value_state') IN ('observed', 'derived')", sql)
        self.assertIn("insured_amount_krw", sql)
        self.assertIn("unknown_reason", sql)

    def test_json_null_value_state_is_rejected_explicitly(self):
        sql = read(PERSONAL / "03_components_value_state.sql")
        # A JSON null casts to SQL NULL, and a nullable domain cast accepts SQL NULL,
        # so the function must reject NULL before the cast.
        self.assertIn("(e ->> 'fact_source') IS NULL OR (e ->> 'confirm_party') IS NULL OR (e ->> 'value_state') IS NULL", sql)
        self.assertLess(sql.index("(e ->> 'value_state') IS NULL"), sql.index("::vocab_value_state"))

    def test_migration_refuses_to_strand_old_components(self):
        sql = read(PERSONAL / "03_components_value_state.sql")
        self.assertIn("WHERE NOT personal.components_valid(components)", sql)
        self.assertIn("without a valid value_state", sql)


class Wiring(unittest.TestCase):
    def test_apply_scripts_run_the_new_migrations_in_order(self):
        public = read(PUBLIC / "apply.sh")
        self.assertLess(public.index("04_premium_derivation.sql"), public.index("05_premium_unknown_amount.sql"))
        personal = read(PERSONAL / "apply.sh")
        self.assertLess(personal.index("02_grants.sql"), personal.index("03_components_value_state.sql"))

    def test_upgrade_test_starts_from_the_previous_schema(self):
        test_sh = read(PUBLIC / "test.sh")
        # Public: build a 04-state DB from 01_schema.sql, then apply 05.
        self.assertIn('CREATE DATABASE \\"$AGUARD\\"', test_sh)
        aguard = test_sh[test_sh.index('CREATE DATABASE \\"$AGUARD\\"'):]
        aguard_setup = aguard[:aguard.index("must_ok \"schema before 05")]
        self.assertIn('$here/01_schema.sql', aguard_setup)
        self.assertIn('$here/04_premium_derivation.sql', aguard_setup)
        self.assertNotIn('$here/05_premium_unknown_amount.sql', aguard_setup)
        self.assertIn("05_premium_unknown_amount.sql", aguard)
        # Personal: build a 02-state DB from 01_schema.sql, then apply 03.
        self.assertIn('CREATE DATABASE \\"$PUP\\"', test_sh)
        pup = test_sh[test_sh.index('CREATE DATABASE \\"$PUP\\"'):]
        pup_setup = pup[:pup.index("must_ok \"schema before 03")]
        self.assertIn('$db_dir/personal/01_schema.sql', pup_setup)
        self.assertIn('$db_dir/personal/02_grants.sql', pup_setup)
        self.assertNotIn('$db_dir/personal/03_components_value_state.sql', pup_setup)
        self.assertIn("03_components_value_state.sql", pup)

    def test_docs_describe_the_numbered_upgrade_route(self):
        readme = read(DB / "README.md")
        self.assertIn("05_premium_unknown_amount.sql", readme)
        self.assertIn("03_components_value_state.sql", readme)
        self.assertIn("02 → 03 → 04 → 05", readme)
        self.assertIn("01 → 03", readme)


if __name__ == "__main__":
    unittest.main()
