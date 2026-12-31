# D-08 · criteria_application

This directory contains no service approval records. Design approval and approval of an individual criterion for service are separate decisions.

The offline verifier in `services/criteria/src/application` accepts a strict JSON record containing `id`, `criteria_release_id`, `applied_criterion_versions`, `defaults_enabled` and `approval_ref`. The reference contains `decision_id`, `approved_by` and an RFC 3339 `recorded_at`. The DEC-D-08 preflight rejects a missing reference, an earlier timestamp, unknown fields, unlisted or duplicate versions, a damaged release, editorial-only sources and priority rules. It requires `defaults_enabled=false` and omits `defaults_basis_ref`. The result is a list of matching version identifiers for local review only. No amounts, statistics, scores or recommendations can be returned.

The preflight cannot prove authority or verify archival delivery. No candidate is applied and the existing raw-file and receipt verification for T-KN-13 remains mandatory. Service activation still needs a real approval trail and separate source verification. Synthetic records exist only in Rust tests.
