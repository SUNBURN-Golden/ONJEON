"""Validate a DEC-D-16 consumer-comprehension confirmation-round result.

The result is the record a T-UX-01 study must produce after the confirmation
round. Recording the thresholds, writing PREREG, or running only the 8-12 person
discovery round is not enough: every task must be judged separately against the
DEC-D-16 numbers, with no task averaged away and no task with three or more
participants repeating the same misunderstanding.

This module is stdlib-only so both the CI checker and the release-readiness
judge can use the same rules. It does not run a study or verify that human
participants existed; it rejects records that omit or miss the required
criteria.
"""
import hashlib
import json
import re
from datetime import datetime
from pathlib import Path

SCHEMA = "onjeon.ux-confirmation.v1"
TASK_IDS = ("U1", "U2", "U3", "U4", "U5", "U6", "U7")
# DEC-D-16 section 3: pass counts as (numerator, denominator) so 12 people means
# at least 10 for U1/U2/U3/U5 and at least 11 for U4/U6/U7.
THRESHOLDS = {
    "U1": (8, 10),
    "U2": (8, 10),
    "U3": (8, 10),
    "U4": (9, 10),
    "U5": (8, 10),
    "U6": (9, 10),
    "U7": (9, 10),
}
DECIMAL_THRESHOLDS = {task: numerator / denominator
                      for task, (numerator, denominator) in THRESHOLDS.items()}
CONFIRMATION_MINIMUM = 12
SAME_MISUNDERSTANDING_LIMIT = 3
OWNER_MARKERS = ("owner confirm", "owner-confirmed", "owner's confirmation",
                 "owner override", "소유자 확인", "사용자 확정", "준태님")
PREREG_FIELDS = frozenset({
    "path", "sha256", "owner_confirmed", "committed_before_first_session",
    "frozen_at", "thresholds", "confirmation_participants_min",
    "same_misunderstanding_fail_at",
})
ROUND_FIELDS = frozenset({
    "kind", "fresh_participants", "round_1_included", "participants_non_experts",
    "virtual_contract_only", "personal_data_used", "health_or_family_data_used",
    "started_at",
})
REPORTING_FIELDS = frozenset({
    "k_of_n", "small_sample_limits_stated", "claims_before_confirmation",
})


def _fail(message):
    raise ValueError(message)


def _require(condition, message):
    if not condition:
        _fail(message)


def _is_int(value):
    return type(value) is int


def _timestamp(value, name):
    _require(isinstance(value, str) and value.strip(),
             f"{name} must be an ISO 8601 timestamp")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        _fail(f"{name} must be an ISO 8601 timestamp")
    _require(parsed.tzinfo is not None, f"{name} must include a timezone")
    return parsed


def _object(value, name, required):
    _require(isinstance(value, dict), f"{name} must be an object")
    missing = required - set(value)
    _require(not missing, f"{name} is missing {sorted(missing)}")
    return value


def _duplicate_checked(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, f"duplicate JSON key: {key}")
        result[key] = value
    return result


def load(path):
    """Load a result JSON file, rejecting duplicate keys."""
    return json.loads(Path(path).read_text(encoding="utf-8"),
                      object_pairs_hook=_duplicate_checked)


def validate(data, base_dir):
    """Raise ValueError unless ``data`` is a passing DEC-D-16 confirmation round.

    ``base_dir`` is the directory that relative PREREG paths resolve against.
    Returns the validated mapping on success.
    """
    _require(isinstance(data, dict), "result must be a JSON object")
    _require(data.get("schema") == SCHEMA, f"schema must be {SCHEMA!r}")

    prereg = _object(data.get("prereg"), "prereg", PREREG_FIELDS)
    _require(prereg["owner_confirmed"] is True,
             "prereg must record the owner's confirmation or override")
    _require(prereg["committed_before_first_session"] is True,
             "prereg must be committed before the first session")
    _require(prereg["thresholds"] == DECIMAL_THRESHOLDS,
             "prereg thresholds must match DEC-D-16 (U1/U2/U3/U5 80%, U4/U6/U7 90%)")
    _require(prereg["confirmation_participants_min"] == CONFIRMATION_MINIMUM,
             "prereg must freeze the 12-or-more confirmation-round sample")
    _require(prereg["same_misunderstanding_fail_at"] == SAME_MISUNDERSTANDING_LIMIT,
             "prereg must freeze the three-person repeated-misunderstanding failure")

    base = Path(base_dir).resolve()
    _require(isinstance(prereg["path"], str) and prereg["path"].strip(),
             "prereg path must be a nonempty relative path")
    prereg_path = (base / prereg["path"]).resolve()
    _require(prereg_path.is_relative_to(base), "prereg path escapes the result directory")
    _require(prereg_path.is_file(), f"prereg file is missing: {prereg['path']}")
    raw = prereg_path.read_bytes()
    _require(re.fullmatch(r"[0-9a-f]{64}", str(prereg["sha256"])) is not None,
             "prereg sha256 must be 64 lowercase hex characters")
    _require(hashlib.sha256(raw).hexdigest() == prereg["sha256"],
             "prereg sha256 does not match the frozen file")
    text = raw.decode("utf-8")
    for marker in ("80%", "90%", "12", "U7"):
        _require(marker in text, f"prereg must record {marker}")
    lowered = text.lower()
    _require(any(marker in lowered for marker in OWNER_MARKERS),
             "prereg must record the owner's confirmation or override")

    round_ = _object(data.get("round"), "round", ROUND_FIELDS)
    _require(round_["kind"] == "confirmation",
             "round kind must be the confirmation round, not round 1")
    _require(round_["round_1_included"] is False,
             "the confirmation round must use fresh participants, not round 1")
    fresh = round_["fresh_participants"]
    _require(_is_int(fresh) and fresh >= CONFIRMATION_MINIMUM,
             f"confirmation round needs at least {CONFIRMATION_MINIMUM} fresh participants")
    for flag in ("participants_non_experts", "virtual_contract_only"):
        _require(round_[flag] is True, f"round.{flag} must be true")
    for flag in ("personal_data_used", "health_or_family_data_used"):
        _require(round_[flag] is False, f"round.{flag} must be false")

    frozen_at = _timestamp(prereg["frozen_at"], "prereg.frozen_at")
    started_at = _timestamp(round_["started_at"], "round.started_at")
    _require(frozen_at <= started_at,
             "prereg must be frozen before the first session starts")

    tasks = data.get("tasks")
    _require(isinstance(tasks, dict) and set(tasks) == set(TASK_IDS),
             f"tasks must contain exactly {', '.join(TASK_IDS)}")
    for task in TASK_IDS:
        item = _object(tasks[task], task, {"k", "n", "same_misunderstanding_max"})
        k, n = item["k"], item["n"]
        _require(_is_int(k) and _is_int(n) and 0 <= k <= n,
                 f"{task}: k and n must be integers with 0 <= k <= n")
        _require(n == fresh,
                 f"{task}: denominator {n} does not match the {fresh} confirmation participants")
        numerator, denominator = THRESHOLDS[task]
        _require(k * denominator >= n * numerator,
                 f"{task}: {k}/{n} is below the DEC-D-16 {numerator}/{denominator} threshold")
        repeated = item["same_misunderstanding_max"]
        _require(_is_int(repeated) and 0 <= repeated <= n,
                 f"{task}: same_misunderstanding_max must be an integer count")
        _require(repeated < SAME_MISUNDERSTANDING_LIMIT,
                 f"{task}: {repeated} participants repeated the same misunderstanding "
                 f"(failure at {SAME_MISUNDERSTANDING_LIMIT})")
    _require(tasks["U7"].get("kind") == "explanation_vs_source",
             "U7 must record the explanation-versus-source task (09 P18)")

    reporting = _object(data.get("reporting"), "reporting", REPORTING_FIELDS)
    for field in ("k_of_n", "small_sample_limits_stated"):
        _require(reporting[field] is True, f"reporting.{field} must be true")
    _require(reporting["claims_before_confirmation"] is False,
             "the record must not claim understanding before the confirmation round")
    _require(data.get("failed_tasks_retested") is True,
             "failed tasks must be fixed and retested with new participants")
    return data
