"""Replay the V0 survey's recorded institution links and verify supplied originals."""

import hashlib
from pathlib import Path


SURVEY_DATE = "2026-10-09"
SURVEY = f"survey_{SURVEY_DATE}.csv"


def project(survey, entities, sources, access_log, listing_sources, fail):
    """Project the recorded survey links by institution, validating their provenance."""
    observed = {(row["purpose"], row["url"], row["attempted_at"], row["result"])
                for _, row in access_log}
    expected = {key for key, (_, _, row) in sources.items()
                if row["retrieved_at"].startswith(SURVEY_DATE + "T")}
    seen = set()
    mapped = {key: [] for key in entities}
    for line, row in survey:
        key = row["source_id"]
        if key in seen:
            fail(SURVEY, line, f"duplicate source_id: {key!r}")
            continue
        seen.add(key)
        if key not in expected:
            fail(SURVEY, line, f"unknown {SURVEY_DATE} source_id {key!r}")
            continue
        source = sources[key][2]
        if row["sha256"] != source["sha256"]:
            fail(SURVEY, line, f"SHA-256 disagrees with sources.csv for {key!r}")
        observation = (row["access_purpose"], source["url"], source["retrieved_at"], source["http_status"])
        if observation not in observed:
            fail(SURVEY, line, f"no matching access_log observation for {key!r}")
        ids = row["institution_ids"].split(";") if row["institution_ids"] else []
        if ids and key not in listing_sources:
            fail(SURVEY, line, f"{key!r} is not an institution list")
        unique = set()
        for ident in ids:
            if ident not in entities:
                fail(SURVEY, line, f"unknown mapped insurer_id {ident!r}")
            elif ident in unique:
                fail(SURVEY, line, f"duplicate mapped insurer_id {ident!r}")
            else:
                unique.add(ident)
                mapped[ident].append(key)
    for key in sorted(expected - seen):
        fail(SURVEY, 1, f"missing survey source {key!r}")
    return mapped


def verify_originals(survey, directory, fail):
    """Verify each recorded body against a local file named by its SHA-256."""
    checked = {}
    for line, row in survey:
        digest = row["sha256"]  # Validated in sources.csv before this function is called.
        if digest not in checked:
            path = Path(directory) / digest
            if path.is_file():
                try:
                    with path.open("rb") as stream:
                        actual = hashlib.file_digest(stream, "sha256").hexdigest()
                    checked[digest] = None if actual == digest else "SHA-256 mismatch"
                except OSError as exc:
                    checked[digest] = f"cannot read original ({exc.strerror})"
            else:
                checked[digest] = "missing original file"
        if checked[digest] is not None:
            fail(SURVEY, line, f"{checked[digest]} for {row['source_id']!r} ({digest})")
