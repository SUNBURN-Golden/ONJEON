"""Synthetic credential shapes required before T-OP-09 provisions a remote or runs scenarios.

These are repeated test characters, never issued credentials. Construct them at runtime so
source scans do not mistake the corpus for credentials. Return labels only, never values.

The preflight has two sides: every corpus value must match, and every ordinary value in
non_secret() must not match. The negative side rejects an empty or all-matching pattern and
pins the non-detection of digest *values* (Cargo.lock checksums, sha256 lines), which share the
bare 32/64-hex shape with R2 secret keys. Bare R2 keys themselves are positive cases, including
a bare key in the same minified JSON object as a digest: only the value assigned to a digest
label (`checksum`, `sha256`, `content_hash`, `tree_hash`, ...) is exempt.
"""
import json

from ..core import Rules, secret_scan

# Pinned labels: deleting a format from corpus() must not silently shrink the preflight.
CASES = (
    "r2-env",
    "r2-env-quoted",
    "r2-json",
    "r2-access-id",
    "r2-access-json",
    "bare-r2-key-32",
    "bare-r2-key-64",
    "bare-r2-key-json",
    "bare-r2-key-mixed-with-digest",
    "s3-secret-key",
    "aws-secret-key-upper",
    "json-token",
    "json-api-key",
    "json-api-key-dotted",
    "json-api-key-sendgrid",
    "sendgrid-unquoted",
    "json-password",
    "single-quoted-token",
    "mixed-case-assignment",
    "aws-long-lived",
    "aws-session",
    "bare-aws-secret-key",
    "bare-aws-secret-key-alphanumeric",
    "bare-aws-secret-key-upper",
    "bare-aws-secret-key-upper-symbols",
    "bare-aws-secret-key-lower",
    "bare-aws-secret-key-lower-symbols",
    "bare-aws-secret-key-digits-symbols",
    "bare-aws-secret-key-path-shaped",
    "bare-aws-secret-key-path-shaped-json",
    "github-classic",
    "github-fine-grained",
    "github-fine-grained-shorter",
    "github-app",
    "github-oauth",
    "bearer-opaque",
    "bearer-jwt",
    "bearer-alphabet",
    "bearer-underscore-leading",
    "bearer-underscore-inside",
    "cloudflare",
    "slack",
    "private-key",
    "pgp-private",
    "pgp-public",
    "pgp-message",
    "pgp-signature",
    "pgp-signed-message",
)


def corpus():
    """Provider shapes, not issued credentials (all payloads repeat test characters)."""
    hex32, hex64 = "a1" * 16, "b2" * 32
    opaque = "SyntheticValue" * 3
    dotted_api_key = "ak." + "ab12" * 4 + "." + "cd34" * 5
    sendgrid_id = "abCD12" * 3 + "efGH"
    sendgrid_key = "SG." + sendgrid_id + "." + "xyZW98_" * 6 + "a"
    path_shaped = "/".join(("abcd" * 3, "efgh" * 3, "ijkl" * 3 + "Mn"))
    return {
        "r2-env": "R2_SECRET_ACCESS_KEY=" + hex64,
        "r2-env-quoted": 'export R2_SECRET_ACCESS_KEY="' + hex64 + '"',
        "r2-json": json.dumps({"R2_SECRET_ACCESS_KEY": hex64}),
        "r2-access-id": "R2_ACCESS_KEY_ID=" + hex32,
        "r2-access-json": json.dumps({"r2_access_key_id": hex32}),
        # R2 keys also appear on their own, without a credential name: a standalone 32-hex access
        # key id and a 64-hex secret access key, plus one as an unlabelled JSON value.
        "bare-r2-key-32": hex32,
        "bare-r2-key-64": hex64,
        "bare-r2-key-json": json.dumps({"value": hex64}),
        # A digest field in the same minified object must exempt only its own value.
        "bare-r2-key-mixed-with-digest": json.dumps({"sha256": "c3" * 32, "value": hex64}),
        "s3-secret-key": "S3_SECRET_ACCESS_KEY=" + hex64,
        "aws-secret-key-upper": "AWS_SECRET_ACCESS_KEY=" + hex64.upper(),
        "json-token": json.dumps({"token": opaque}),
        "json-api-key": json.dumps({"api_key": opaque}),
        "json-api-key-dotted": json.dumps({"api_key": dotted_api_key}),
        "json-api-key-sendgrid": json.dumps({
            "api_key": sendgrid_key,
            "api_key_id": sendgrid_id,
            "name": "Synthetic Key",
            "scopes": ["mail.send"],
        }),
        "sendgrid-unquoted": "SENDGRID_API_KEY=" + sendgrid_key,
        "json-password": json.dumps({"password": opaque}),
        "single-quoted-token": "'token': '" + opaque + "'",
        "mixed-case-assignment": 'r2_Secret_Access_Key = "' + opaque + '"',
        "aws-long-lived": "AKIA" + "Z" * 16,
        "aws-session": "ASIA" + "Z" * 16,
        "bare-aws-secret-key": "zZ8+/" * 8,
        "bare-aws-secret-key-alphanumeric": "zZ8G" * 10,
        "bare-aws-secret-key-upper": "Z9G8" * 10,
        "bare-aws-secret-key-upper-symbols": "Z9+/" * 10,
        "bare-aws-secret-key-lower": "z9g8" * 10,
        "bare-aws-secret-key-lower-symbols": "z9+/" * 10,
        "bare-aws-secret-key-digits-symbols": "89+/" * 10,
        "bare-aws-secret-key-path-shaped": path_shaped,
        "bare-aws-secret-key-path-shaped-json": json.dumps(
            {"$ref": "#/components/schemas/ProfileCreateRequest", "value": path_shaped}),
        "github-classic": "ghp_" + "z" * 36,
        "github-fine-grained": "github_pat_" + "z" * 22 + "_" + "y" * 59,
        "github-fine-grained-shorter": "github_pat_" + "z" * 30,
        "github-app": "ghs_" + "z" * 36,
        "github-oauth": "gho_" + "z" * 36,
        "bearer-opaque": "Authorization: Bearer " + opaque,
        "bearer-jwt": "Bearer " + ".".join(["eyJ" + "z" * 24] * 3),
        "bearer-alphabet": "bearer " + "z" * 20 + ".~+/-_==",
        # RFC 6750 b64token includes "_"; it may lead the payload or sit anywhere inside it.
        "bearer-underscore-leading": "Authorization: Bearer _" + "z" * 20,
        "bearer-underscore-inside": "Bearer " + "abc_defghijklmnopqrstuvwxyz",
        "cloudflare": "cfut_" + "z" * 40,
        "slack": "xoxb-" + "z" * 20,
        "private-key": "-----BEGIN " + "RSA PRIVATE KEY-----",
        "pgp-private": "-----BEGIN " + "PGP PRIVATE KEY BLOCK-----",
        "pgp-public": "-----BEGIN " + "PGP PUBLIC KEY BLOCK-----",
        "pgp-message": "-----BEGIN " + "PGP MESSAGE-----",
        "pgp-signature": "-----BEGIN " + "PGP SIGNATURE-----",
        "pgp-signed-message": "-----BEGIN " + "PGP SIGNED MESSAGE-----",
    }


def non_secret():
    """Ordinary values the rules must leave alone. Digest *contexts* share the hex key shape but
    are not credentials; a bare hex value is a positive case above, not an exception here."""
    hex32, hex64 = "a1" * 16, "b2" * 32
    return {
        "plain-text": "public documentation",
        "empty-r2-assignment": "R2_SECRET_ACCESS_KEY=",
        "short-r2-value": "R2_SECRET_ACCESS_KEY=short",
        "short-json-token": '"token": "short"',
        "short-dotted-json-api-key": json.dumps({"api_key": "v1.short.key"}),
        "bearer-placeholder": "Bearer <redacted>",
        "bearer-shell-variable": "Bearer ${TOKEN}",
        "api-key-variable": "api_key=${API_KEY}",
        "source-identifier": "token = self.credentials.token(name, task_id)",
        "source-module-call": "token = base64.b64encode(data)",
        "hex-31": "a" * 31,
        "hex-33": "a" * 33,
        "git-oid-40": "a" * 40,
        "aws-shape-39": "zZ8G" * 9 + "zZ8",
        "aws-shape-41": "zZ8G" * 10 + "z",
        "aws-shape-in-identifier": "prefix_" + "zZ8G" * 10,
        "relative-path": "path: ../../packages/schemas/codegen/generated/dart",
        "openapi-reference": '"$ref": "#/components/schemas/ProfileCreateRequest"',
        "codegen-output-path": "  packages/schemas/codegen/generated/dart/       Dart",
        "schema-property-path": "  properties/required/additionalProperties (false for structs)",
        "registry-company-name": "dart-847cc169," + "PYRAMISGROUPTRUSTFOR" + "EMPLOYEEBENEFITPLANS,",
        "public-http-route": "POST /gw/api/product/disclosure/product/" + "prdt/{salesPrdtList}",
        "public-url-path": "kpub.knia.or.kr/productDisc/" + "lostHealth/lostHealthInfo.do",
        "public-source-path": "services/personal/src/consultation/" + "share.rs",
        "evidence-path": "audit7-ci-static/docs/blueprint/" + "validation/samples.csv",
        "codegen-evidence-log": "packages/schemas/codegen/evidence/rule02.log",
        "codegen-evidence-log-backup": "packages/schemas/codegen/evidence/rule02.log.backup",
        "result-path-lower": "src/consumer/coverage/benefitdetailmodel.json",
        "result-path-mixed": "src/consumer/coverage/BenefitDetailModel.json",
        "synthetic-invalid-sha-log": "(sha='" + "g" * 40 + "') ... FAIL",
        "github-prefix-only": "github_pat_",
        "github-short-placeholder": "github_pat_" + "example",
        "hex-63": "a" * 63,
        "hex-65": "a" * 65,
        "hex-128": "a" * 128,
        "hex-in-identifier": "prefix_" + "a" * 32,
        "hex-with-suffix": "a" * 64 + "_suffix",
        "cargo-lock-checksum": 'checksum = "' + hex64 + '"',
        "json-sha256": '"sha256": "' + hex64 + '"',
        "sha256-line": "sha256:" + hex64,
        "tree-hash": 'tree_hash = "' + hex32 + '"',
        "content-hash": '"content_hash": "' + hex64 + '"',
    }


def missing_cases(rules_path):
    return check(rules_path)[1]


def check(rules_path):
    """Return the compiled patterns and the labels of any failed preflight cases."""
    with open(rules_path, encoding="utf-8") as source:
        rules = Rules(json.load(source))
    raw_patterns = rules.get("preserve_manifest.secret_patterns.patterns")
    if not isinstance(raw_patterns, list) or not all(isinstance(p, str) for p in raw_patterns):
        raise ValueError("secret_patterns.patterns must be a list of strings")
    pats = secret_scan.patterns(rules)
    failed = []
    if any(not p.strip() for p in raw_patterns):
        failed.append("empty-pattern")
    present = corpus()
    failed += [f"missing-format:{label}" for label in CASES if label not in present]
    failed += [f"missing-format:{label}" for label, value in present.items() if not secret_scan.count(pats, value)]
    failed += [f"non-secret:{label}" for label, value in non_secret().items() if secret_scan.count(pats, value)]
    return pats, failed
