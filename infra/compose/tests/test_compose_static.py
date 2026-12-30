"""로컬 Compose 정적 시험(docker 불필요). 실제 기동은 smoke.sh의 2단계가 확인한다.

지키는 것:
- 저장소의 어느 파일에도 비밀값이 없다(compose는 값 없이 .env 참조만, .env.example의 비밀 항목은 비어 있다).
- Compose와 VM 점검의 PR 본문 초안은 PR 설명에 둔다.
- 공개 DB와 개인 DB는 서로 다른 서버·사용자·비밀번호·볼륨·네트워크이고, 환경 변수 이름도 겹치지 않는다.
- 호스트 포트는 127.0.0.1에만 묶이고, 이미지는 버전 태그와 SHA-256 다이제스트로 고정되어 있다.
- up.sh가 만드는 .env는 모든 비밀값이 채워지고 서로 다르며, 다시 실행해도 바뀌지 않는다.
- 객체 저장소 신원 파일은 공개 앱에 원본 읽기·목록과 파생 쓰기를, 개인 앱에 개인 버킷만 준다.
- 신원 파일은 소유자만 여는 디렉터리(700) 안의 644 파일이다: 다른 호스트 사용자는 못 읽고, 컨테이너 사용자는 root가 아니어도 읽는다.
- smoke.sh의 부정 검사는 임의의 실패를 통과로 세지 않는다(거부 사유·응답 없음·접근 거부 응답을 요구).
"""
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

COMPOSE = Path(__file__).resolve().parent.parent
LEGACY_COMPOSE = "tests/legacy-compose.yml"
COMPOSE_FILES = ("docker-compose.yml", LEGACY_COMPOSE)
PINNED_IMAGE = re.compile(r"[a-z0-9][a-z0-9._:/-]*:[0-9][0-9A-Za-z._-]*@sha256:(?P<digest>[0-9a-f]{64})")
SECRET_LOOKING = re.compile(r"\b[0-9a-f]{32,}\b|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY")
TEXT_SUFFIXES = {".sh", ".yml", ".psql", ".md", ".example", ".gitignore"}
SECRET_SUFFIX = re.compile(r"^[A-Z0-9_]+(_PASSWORD|_SECRET_KEY|_ACCESS_KEY)$")


def read(name):
    return (COMPOSE / name).read_text(encoding="utf-8")


def shipped_files():
    """검사 대상: 이 디렉터리의 추적 대상 파일(시험 코드·실행 증거·생성 파일 제외)."""
    out = []
    for p in sorted(COMPOSE.rglob("*")):
        rel = p.relative_to(COMPOSE)
        if not p.is_file() or rel.parts[0] in {"tests", "evidence", ".generated", "__pycache__"} or rel.name == ".env":
            continue
        if p.suffix in TEXT_SUFFIXES or p.name in {".env.example", ".gitignore"}:
            out.append(p)
    return out


def resolve_image_field(loader, node, other_nodes):
    if not isinstance(node, yaml.MappingNode):
        other_nodes.append(node)
        return None
    loader.flatten_mapping(node)
    image = None
    for key, value in node.value:
        other_nodes.append(key)
        if isinstance(key, yaml.ScalarNode) and key.value == "image":
            image = value
            if isinstance(value, yaml.ScalarNode):
                continue
        other_nodes.append(value)
    return image


def compose_image_fields(text):
    """Resolve service images and collect the roots of non-image YAML fields."""
    loader = yaml.SafeLoader(text)
    try:
        document = loader.get_single_node()
        images = {}
        other_nodes = []
        if isinstance(document, yaml.MappingNode):
            for key, value in document.value:
                other_nodes.append(key)
                field = key.value if isinstance(key, yaml.ScalarNode) else ""
                if field == "services" and isinstance(value, yaml.MappingNode):
                    for name, service in value.value:
                        other_nodes.append(name)
                        if isinstance(name, yaml.ScalarNode):
                            images[name.value] = resolve_image_field(loader, service, other_nodes)
                        else:
                            other_nodes.append(service)
                elif field.startswith("x-"):
                    # Top-level extensions may declare a shared image or a service template.
                    if not isinstance(value, yaml.ScalarNode):
                        resolve_image_field(loader, value, other_nodes)
                else:
                    other_nodes.append(value)
        return images, other_nodes
    finally:
        loader.dispose()


def referenced_nodes(roots):
    """Include all descendants, visiting shared or recursive aliases once."""
    nodes = set()
    pending = list(roots)
    while pending:
        node = pending.pop()
        if node in nodes:
            continue
        nodes.add(node)
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                pending.extend((key, value))
        elif isinstance(node, yaml.SequenceNode):
            pending.extend(node.value)
    return nodes


def mask_compose_image_digests(name, text):
    if name not in COMPOSE_FILES:
        return text

    images, other_nodes = compose_image_fields(text)
    # Aliases share the same YAML node and source span as their anchor.
    image_nodes = {image for image in images.values() if isinstance(image, yaml.ScalarNode)}
    image_ends = {node.end_mark.index for node in image_nodes - referenced_nodes(other_nodes)}
    spans = []
    # The node can start at an anchor or tag before the scalar token. Both end at the same mark.
    for token in yaml.scan(text, Loader=yaml.SafeLoader):
        end = token.end_mark.index
        if not isinstance(token, yaml.ScalarToken) or end not in image_ends:
            continue
        match = PINNED_IMAGE.fullmatch(token.value)
        if match:
            start = token.start_mark.index
            if token.style in {"|", ">"}:
                # A block scalar token includes its header, which can contain a comment.
                start += len(text[start:end].splitlines(keepends=True)[0])
            start = text.find(match[0], start, end)
            if start != -1:
                spans.append((start + match.start("digest"), start + match.end("digest")))
    # Preserve the source around each digest, including comments and labels.
    for start, end in sorted(spans, reverse=True):
        text = text[:start] + "<digest>" + text[end:]
    return text


def service_blocks(compose_text):
    """최상위 services: 아래의 서비스 이름 -> 본문. 이 저장소의 compose 파일은 2칸 들여쓰기 형식을 지킨다."""
    m = re.search(r"^services:\n(.*?)(?=^\S)", compose_text, re.S | re.M)
    assert m, "services section not found"
    parts = re.split(r"^  ([a-z0-9-]+):[ ]*\n", m.group(1), flags=re.M)
    return {parts[i]: parts[i + 1] for i in range(1, len(parts), 2)}


def env_names(block):
    return set(re.findall(r"\$\{([A-Z0-9_]+)", block))


def postgres_settings(compose_text, service_name):
    """YAML의 services 아래에서 지정한 서비스의 PostgreSQL 명령을 읽는다."""
    args = yaml.safe_load(compose_text)["services"][service_name].get("command")
    assert isinstance(args, list) and args[:1] == ["postgres"], f"{service_name}: Expected a postgres command list"
    flags, settings = args[1::2], args[2::2]
    assert flags == ["-c"] * len(settings) and all(
        isinstance(setting, str) and "=" in setting for setting in settings
    ), f"{service_name}: Expected -c name=value pairs in the postgres command"
    effective_settings = {}
    for setting in settings:
        name, value = setting.split("=", 1)
        assert re.fullmatch(r"[A-Za-z0-9_.-]+", name), f"Expected a PostgreSQL setting name, got {name!r}"
        # PostgreSQL은 -c 설정 이름의 대소문자를 구분하지 않고 하이픈을 밑줄로 바꾼다.
        effective_settings[name.lower().replace("-", "_")] = value
    return effective_settings


def run_lib(state_dir, script, env_extra=None):
    env = dict(os.environ, ONJEON_COMPOSE_STATE_DIR=str(state_dir), **(env_extra or {}))
    return subprocess.run(["bash", "-c", f'. "{COMPOSE}/lib.sh"; set -e; {script}'],
                          env=env, capture_output=True, text=True)


def parse_env(path):
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            out[k] = v
    return out


class RepositoryHygiene(unittest.TestCase):
    def test_pr_body_drafts_are_absent(self):
        root = COMPOSE.parent.parent
        for draft in (
            "infra/compose/PR_본문.md",
            "docs/vm_check/2026-10-16/PR_본문.md",
        ):
            with self.subTest(draft=draft):
                self.assertFalse(
                    os.path.lexists(root / draft), f"{draft}: keep this text in the PR description"
                )


class NoSecrets(unittest.TestCase):
    def test_compose_has_no_literal_credentials(self):
        for n, line in enumerate(read("docker-compose.yml").splitlines(), 1):
            m = re.match(r"\s+([A-Z0-9_]*(PASSWORD|SECRET|ACCESS_KEY)[A-Z0-9_]*):\s*(.*)", line)
            if m and not m.group(1).endswith("_ENDPOINT_URL"):
                self.assertRegex(m.group(3), r"^\$\{[A-Z0-9_]+:\?[^}]+\}$",
                                 f"docker-compose.yml:{n}: {m.group(1)} must be a required ${{VAR:?...}} reference")

    def test_env_example_secret_entries_are_empty(self):
        env = parse_env(COMPOSE / ".env.example")
        secrets = [k for k in env if SECRET_SUFFIX.match(k)]
        self.assertGreaterEqual(len(secrets), 10)
        for k in secrets:
            self.assertEqual(env[k], "", f".env.example must not carry a value for {k}")

    def test_no_secret_looking_strings_in_shipped_files(self):
        for p in [*shipped_files(), COMPOSE / LEGACY_COMPOSE]:
            text = mask_compose_image_digests(p.relative_to(COMPOSE).as_posix(), p.read_text(encoding="utf-8"))
            if p.name == "PR_본문.md":  # 대상 커밋 SHA(40자리)는 여기서만 허용한다. 그 외 패턴은 그대로 검사한다.
                text = re.sub(r"\b[0-9a-f]{40}\b", "<sha>", text)
            self.assertIsNone(SECRET_LOOKING.search(text), f"{p.name}: secret-looking string")

    def test_only_valid_compose_image_digests_are_exempt(self):
        digest = "a" * 64
        reference = f"postgres:16.15-alpine@sha256:{digest}"
        base = "services:\n  db:\n"
        for name in COMPOSE_FILES:
            with self.subTest(name=name):
                for text in (
                    base + f'    "image": "{reference}"\n',
                    f"x-db: &db {{image: {reference}}}\n" + base + "    <<: *db\n",
                    f"x-image: &pg {reference}\n" + base + "    image: *pg\n",
                ):
                    self.assertEqual(mask_compose_image_digests(name, text), text.replace(digest, "<digest>"))
                for line in (
                    f"    environment: {{POSTGRES_PASSWORD: 'sha256:{digest}'}}\n",
                    f"    # image: {reference}\n    restart: 'no'\n",
                    f"    image: {reference}a\n",
                    f"    image: {reference.replace('sha256', 'sha512')}\n",
                    f"    image: {reference.replace(':16.15-alpine', '')}\n",
                ):
                    text = base + line
                    self.assertEqual(mask_compose_image_digests(name, text), text)
        text = base + f"    image: {reference}\n"
        self.assertEqual(mask_compose_image_digests("scripts/example.yml", text), text)

    def test_comment_between_image_anchor_and_scalar_is_scanned(self):
        digest = "c" * 64
        prefix = "postgres:16.15-alpine@sha256:"
        reference = prefix + digest
        wrapped = "\\\n      ".join((prefix + digest[:24], digest[24:48], digest[48:]))
        text = f'services:\n  db:\n    image: &pg # {reference}\n      "{wrapped}"\n'

        images, _ = compose_image_fields(text)
        self.assertEqual(images["db"].value, reference)
        for name in COMPOSE_FILES:
            with self.subTest(name=name):
                masked = mask_compose_image_digests(name, text)
                self.assertEqual(masked, text)
                self.assertRegex(masked, SECRET_LOOKING)

    def test_block_image_scalar_header_comment_is_scanned(self):
        digest = "d" * 64
        prefix = "postgres:16.15-alpine@sha256:"
        header = f"services:\n  db:\n    image: |- # {prefix}{digest}\n"
        for name in COMPOSE_FILES:
            with self.subTest(name=name):
                masked = mask_compose_image_digests(name, header + f"      {prefix}{digest}\n")
                self.assertEqual(masked, header + f"      {prefix}<digest>\n")
                self.assertRegex(masked, SECRET_LOOKING)

    def test_service_label_named_image_is_scanned(self):
        digest = "b" * 64
        reference = f"postgres:16.15-alpine@sha256:{digest}"
        for name in COMPOSE_FILES:
            with self.subTest(name=name):
                text = f"services:\n  db:\n    labels:\n      image: {reference}\n    image: {reference}\n"
                masked = mask_compose_image_digests(name, text)
                self.assertEqual(masked, text.removesuffix(digest + "\n") + "<digest>\n")
                self.assertRegex(masked, SECRET_LOOKING)

    def test_image_alias_does_not_exempt_its_source_label(self):
        reference = "postgres:16.15-alpine@sha256:" + "b" * 64
        text = f"services:\n  db:\n    labels:\n      image: &label {reference}\n    image: *label\n"
        self.assertEqual(mask_compose_image_digests("docker-compose.yml", text), text)

    def test_image_anchor_reused_in_labels_is_scanned(self):
        reference = "postgres:16.15-alpine@sha256:" + "b" * 64
        for name in COMPOSE_FILES:
            for text in (
                f"services:\n  db:\n    image: &pg {reference}\n    labels: {{image: *pg}}\n",
                f"x-image: &pg {reference}\nservices:\n  db:\n    image: *pg\n    labels: {{image: *pg}}\n",
                f"x-db: &db {{image: {reference}}}\nservices:\n  db:\n    <<: *db\n    labels:\n      <<: *db\n",
            ):
                with self.subTest(name=name, text=text):
                    masked = mask_compose_image_digests(name, text)
                    self.assertEqual(masked, text)
                    self.assertRegex(masked, SECRET_LOOKING)

    def test_extension_used_as_labels_does_not_exempt_its_image_key(self):
        digest = "b" * 64
        reference = f"postgres:16.15-alpine@sha256:{digest}"
        text = f"x-labels: &labels\n  image: {reference}\nservices:\n  db:\n    labels:\n      <<: *labels\n"
        self.assertEqual(mask_compose_image_digests("docker-compose.yml", text), text)
    def test_no_model_identifiers_in_shipped_files(self):
        pattern = re.compile("|".join(["clau" + "de", "gp" + "t-", "gem" + "ini", "anthro" + "pic", "open" + "ai"]), re.I)
        for p in shipped_files():
            self.assertIsNone(pattern.search(p.read_text(encoding="utf-8")), f"{p.name}: model identifier")

    def test_generated_and_env_files_are_gitignored(self):
        ignore = read(".gitignore").splitlines()
        self.assertIn(".env", ignore)
        self.assertIn(".generated/", ignore)

    def test_zone_sql_takes_values_from_environment(self):
        sql = read("initdb/zone-init.psql")
        self.assertNotRegex(sql, r"(?i)password\s+'")
        for var in ("APP_DB_USER", "APP_DB_PASSWORD", "ONJEON_ZONE"):
            self.assertIn(f"\\getenv", sql)
            self.assertIn(var, sql)
        self.assertIn("REVOKE ALL ON DATABASE", sql)
        self.assertIn("NOSUPERUSER", sql)


class ComposeShape(unittest.TestCase):
    def setUp(self):
        self.text = read("docker-compose.yml")
        self.services = service_blocks(self.text)

    def test_expected_services(self):
        self.assertEqual(set(self.services), {
            "db-public", "db-private", "s3-public", "s3-private", "s3-init-public",
            "s3-init-private", "s3-check-public", "s3-check-private",
        })

    def test_every_variable_is_declared_in_env_example(self):
        declared = set(parse_env(COMPOSE / ".env.example"))
        used = env_names(self.text) - {"ONJEON_S3_CONFIG_DIR"}  # 이 변수는 up.sh가 정한다
        self.assertEqual(used - declared, set())

    def test_host_ports_bind_loopback_only(self):
        ports = re.findall(r'^\s+- "([^"]*:\d+)"\s*$', self.text, re.M)
        self.assertEqual(len(ports), 4)
        for p in ports:
            self.assertTrue(p.startswith("127.0.0.1:"), p)

    def test_images_are_pinned(self):
        for name in COMPOSE_FILES:
            with self.subTest(name=name):
                self.assert_service_images_pinned(name, read(name))

    def assert_service_images_pinned(self, name, text):
        images, _ = compose_image_fields(text)
        self.assertTrue(images, f"{name}: expected services")
        for service, image in images.items():
            reference = image.value if isinstance(image, yaml.ScalarNode) else ""
            self.assertTrue(PINNED_IMAGE.fullmatch(reference) and "latest" not in reference,
                            f"{name}: {service} needs a version tag and SHA-256 digest")

    def test_quoted_service_image_override_must_be_pinned(self):
        original = "  db-public:\n    <<: *postgres\n"
        self.assertIn(original, self.text)
        override = original + '    "image": postgres:16.15-alpine'
        pinned = self.text.replace(original, override + "@sha256:" + "a" * 64 + "\n", 1)
        self.assert_service_images_pinned("docker-compose.yml", pinned)
        mutated = self.text.replace(original, override + "\n", 1)
        with self.assertRaisesRegex(AssertionError, "db-public needs a version tag and SHA-256 digest"):
            self.assert_service_images_pinned("docker-compose.yml", mutated)

    def test_legacy_service_requires_a_complete_image_pin(self):
        original = read(LEGACY_COMPOSE)
        for suffix in ("", "@sha256:" + "a" * 63):
            with self.subTest(suffix_length=len(suffix)):
                mutated = re.sub(r"@sha256:[0-9a-f]{64}", suffix, original)
                self.assertNotEqual(mutated, original)
                with self.assertRaisesRegex(AssertionError, "s3 needs a version tag and SHA-256 digest"):
                    self.assert_service_images_pinned(LEGACY_COMPOSE, mutated)

    def test_public_and_private_databases_share_nothing(self):
        pub, prv = self.services["db-public"], self.services["db-private"]
        shared_vars = env_names(pub) & env_names(prv)
        self.assertEqual(shared_vars, set(), "db-public and db-private must read different variables")
        self.assertIn("ONJEON_ZONE: public", pub)
        self.assertIn("ONJEON_ZONE: private", prv)
        self.assertIn("public-db-data:", pub)
        self.assertIn("private-db-data:", prv)
        self.assertNotIn("private-db-data", pub)
        self.assertNotIn("public-db-data", prv)
        self.assertIn("networks: [public-zone]", pub)
        self.assertIn("networks: [private-zone]", prv)

    def assert_private_database_log_settings(self, compose_text):
        settings = postgres_settings(compose_text, "db-private")
        for name, value in {
            "log_statement": "none",
            "log_min_duration_statement": "-1",
            "log_min_error_statement": "panic",
            # 제약 위반의 DETAIL("Failing row contains (...)")에 값이 실리지 않게 한다.
            "log_error_verbosity": "terse",
            # 오류 본문이 값을 인용할 수 있으므로 ERROR 수준 자체를 서버 로그에서 뺀다.
            "log_min_messages": "log",
        }.items():
            self.assertEqual(settings.get(name), value, f"db-private command must set {name}={value}")

    def test_private_database_does_not_log_statements(self):
        self.assert_private_database_log_settings(self.text)
        public_settings = postgres_settings(self.text, "db-public")
        self.assertNotIn("log_min_messages", public_settings)
        self.assertNotIn("log_statement", public_settings)

    def test_private_database_logging_setting_must_be_in_command(self):
        option = "      - -c\n      - log_min_messages=log\n"
        self.assertIn(option, self.text)
        for label, replacement in {
            "comment only": "",
            "different field": "    labels:\n      - log_min_messages=log\n",
            "different value": option.replace("=log", "=warning"),
        }.items():
            with self.subTest(label=label):
                with self.assertRaisesRegex(AssertionError, "db-private command must set log_min_messages=log"):
                    self.assert_private_database_log_settings(self.text.replace(option, replacement, 1))

        unpaired = self.text.replace(option, "      - log_min_messages=log\n", 1)
        with self.assertRaisesRegex(AssertionError, "Expected -c name=value pairs"):
            self.assert_private_database_log_settings(unpaired)

    def test_private_database_logging_uses_last_assignment(self):
        required = "      - -c\n      - log_min_messages=log\n"
        self.assertIn(required, self.text)
        for assignment in (
            "log_min_messages=warning",
            "LOG_MIN_MESSAGES=warning",
            "log-min-messages=warning",
            "'log_min_messages=warning'",
            '"log_min_messages=warning"',
            r'"log\u005fmin_messages=warning"',
            "!!str log_min_messages=warning",
        ):
            with self.subTest(assignment=assignment):
                warning = f"      - -c\n      - {assignment} # later assignment\n"
                with self.assertRaisesRegex(AssertionError, "db-private command must set log_min_messages=log"):
                    self.assert_private_database_log_settings(self.text.replace(required, required + warning, 1))
                self.assert_private_database_log_settings(self.text.replace(required, required + warning + required, 1))

    def test_private_database_logging_ignores_command_in_extension_string(self):
        start = self.text.index("    command:\n      - postgres\n")
        end = self.text.index("    ports:", start)
        command = self.text[start:end]
        self.assertIn("log_min_messages=log", command)
        example = f'    x-command-example: "PostgreSQL settings\n{command}    "\n'
        warning_command = command.replace("log_min_messages=log", "log_min_messages=warning")
        compose = self.text[:start] + example + warning_command + self.text[end:]
        with self.assertRaisesRegex(AssertionError, "db-private command must set log_min_messages=log"):
            self.assert_private_database_log_settings(compose)

    def test_postgres_command_allows_yaml_comments(self):
        block = (
            "services:\n"
            "  db-private:\n"
            "    command: # PostgreSQL arguments\n"
            "      - postgres\n"
            "      # - log_min_messages=warning\n"
            "      - -c\n"
            "      - log_min_messages=log # hide error text\n"
        )
        inline = (
            "services:\n"
            "  db-private:\n"
            '    command: [postgres, -c, "log_line_prefix=session # %p "] # log_statement=all\n'
        )
        self.assertEqual(postgres_settings(block, "db-private"), {"log_min_messages": "log"})
        self.assertEqual(postgres_settings(inline, "db-private"), {"log_line_prefix": "session # %p "})

    def test_postgres_command_decodes_quoted_block_items(self):
        block = (
            "services:\n"
            "  db-private:\n"
            "    command:\n"
            '      - "postgres"\n'
            "      - '-c' # flag\n"
            "      - 'log_line_prefix=it''s # %p ' # retain the quoted hash\n"
            '      - "-c"\n'
            '      - "log_min_messages=log" # hide error text\n'
        )
        self.assertEqual(
            postgres_settings(block, "db-private"), {"log_line_prefix": "it's # %p ", "log_min_messages": "log"},
        )

    def test_databases_use_scram_and_health_check_over_tcp(self):
        for name in ("db-public", "db-private"):
            self.assertIn("password_encryption=scram-sha-256", self.services[name])
        self.assertIn("auth-host=scram-sha-256", self.text)
        for name in ("db-public", "db-private"):
            self.assertIn("pg_isready -h 127.0.0.1", self.services[name])

    def test_storage_backends_mount_only_their_own_volume_and_identities(self):
        for zone in ("public", "private"):
            store = self.services[f"s3-{zone}"]
            self.assertIn("<<: *seaweedfs", store)
            host_port = "S3_API_PORT-18333" if zone == "public" else "S3_PRIVATE_API_PORT-18334"
            self.assertEqual(re.findall(r'^      - "(127\.0\.0\.1:.*)"$', store, re.M),
                             [f"127.0.0.1:${{{host_port}}}:8333"])
            mounts = re.search(r"    volumes:\n((?:      - .*\n)+)", store)[1].splitlines()
            self.assertEqual([line.strip()[2:] for line in mounts], [
                f"s3-{zone}-data:/data",
                f"${{ONJEON_S3_CONFIG_DIR:?run infra/compose/up.sh}}/s3-{zone}.json:/etc/seaweedfs/s3.json:ro",
            ])

    def test_only_public_store_has_the_raw_access_rollout_label(self):
        label = "io.onjeon.raw-public-access: read-only"
        self.assertIn(label, self.services["s3-public"])
        self.assertEqual(self.text.count(label), 1)

    def test_all_services_attach_only_to_their_own_zone(self):
        for name, block in self.services.items():
            zone = name.rsplit("-", 1)[1]
            self.assertEqual(re.findall(r"^    networks: (.+)$", block, re.M), [f"[{zone}-zone]"])

    def test_clients_use_zone_endpoint_buckets_and_role_specific_credentials(self):
        for zone, buckets in (("public", {"S3_PUBLIC_RAW_BUCKET", "S3_PUBLIC_DERIVED_BUCKET"}),
                              ("private", {"S3_PRIVATE_BUCKET"})):
            init = self.services[f"s3-init-{zone}"]
            check = self.services[f"s3-check-{zone}"]
            self.assertIn(f"command: &{zone}-buckets", init)
            self.assertIn(f"command: *{zone}-buckets", check)
            self.assertIn("profiles: [check]", check)
            self.assertIn(f'entrypoint: ["/bin/sh", "/scripts/check-objects.sh", "{zone}"]', check)
            for block, role, args in ((init, "_ADMIN", buckets), (check, "", set())):
                self.assertIn(f"AWS_ENDPOINT_URL: http://s3-{zone}:8333", block)
                prefix = f"S3_{zone.upper()}{role}"
                self.assertEqual(env_names(block), {f"{prefix}_ACCESS_KEY", f"{prefix}_SECRET_KEY"} | args)

    def test_compose_files_referenced_by_mounts_exist(self):
        for rel in re.findall(r"^\s+- \./([^:]+):", self.text, re.M):
            self.assertTrue((COMPOSE / rel).exists(), rel)


class EnvGeneration(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="onjeon-compose-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def test_ensure_env_fills_unique_secrets_and_is_idempotent(self):
        r = run_lib(self.tmp, "ensure_env")
        self.assertEqual(r.returncode, 0, r.stderr)
        env_file = self.tmp / ".env"
        self.assertEqual(stat.S_IMODE(env_file.stat().st_mode), 0o600)
        example, env = parse_env(COMPOSE / ".env.example"), parse_env(env_file)
        self.assertEqual(set(env), set(example))
        secrets = [k for k in example if SECRET_SUFFIX.match(k)]
        values = [env[k] for k in secrets]
        self.assertTrue(all(len(v) >= 20 for v in values))
        self.assertEqual(len(set(values)), len(values), "every secret must differ")
        for k in set(example) - set(secrets):
            self.assertEqual(env[k], example[k], f"{k} must keep its example value")
        first = env_file.read_text(encoding="utf-8")
        self.assertEqual(run_lib(self.tmp, "ensure_env").returncode, 0)
        self.assertEqual(env_file.read_text(encoding="utf-8"), first, "second run must not change .env")

    def test_ensure_env_keeps_a_value_the_user_set(self):
        (self.tmp / ".env").write_text("PUBLIC_DB_ADMIN_PASSWORD=chosen-by-user\nS3_PRIVATE_API_PORT=18444\n",
                                       encoding="utf-8")
        self.assertEqual(run_lib(self.tmp, "ensure_env").returncode, 0)
        env = parse_env(self.tmp / ".env")
        self.assertEqual(env["PUBLIC_DB_ADMIN_PASSWORD"], "chosen-by-user")
        self.assertEqual(env["S3_PRIVATE_API_PORT"], "18444")

    def test_ensure_env_adds_keys_new_in_example_without_touching_existing(self):
        # 예전에 만든 .env는 이후 .env.example에 키가 늘어도 그대로 쓸 수 있어야 한다.
        (self.tmp / ".env").write_text("PUBLIC_DB_ADMIN_PASSWORD=chosen-by-user\nPUBLIC_DB_NAME=my_db\n", encoding="utf-8")
        self.assertEqual(run_lib(self.tmp, "ensure_env").returncode, 0)
        env = parse_env(self.tmp / ".env")
        example = parse_env(COMPOSE / ".env.example")
        self.assertEqual(set(example) - set(env), set())
        self.assertEqual(env["PUBLIC_DB_NAME"], "my_db")
        self.assertEqual(env["PUBLIC_DB_ADMIN_PASSWORD"], "chosen-by-user")
        self.assertTrue(env["PRIVATE_DB_ADMIN_PASSWORD"])

    def test_ensure_env_leaves_no_temp_files(self):
        run_lib(self.tmp, "ensure_env")
        self.assertEqual(sorted(p.name for p in self.tmp.iterdir()), [".env"])


class ObjectStoreIdentities(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="onjeon-compose-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def render(self, ensure=True):
        return run_lib(self.tmp, ("ensure_env; " if ensure else "") + "render_s3_config")

    def test_each_zone_identity_reaches_only_its_buckets(self):
        r = self.render()
        self.assertEqual(r.returncode, 0, r.stderr)
        env = parse_env(self.tmp / ".env")
        raw, derived, private = (env[k] for k in ("S3_PUBLIC_RAW_BUCKET", "S3_PUBLIC_DERIVED_BUCKET", "S3_PRIVATE_BUCKET"))
        for zone, actions in (
            ("public", [f"Read:{raw}", f"List:{raw}", f"Read:{derived}", f"Write:{derived}", f"List:{derived}"]),
            ("private", [f"Read:{private}", f"Write:{private}", f"List:{private}"]),
        ):
            path = self.tmp / ".generated" / f"s3-{zone}.json"
            ids = {i["name"]: i for i in json.loads(path.read_text())["identities"]}
            self.assertEqual(set(ids), {f"{zone}-admin", f"{zone}-zone"})
            self.assertIn("Admin", ids[f"{zone}-admin"]["actions"])
            self.assertCountEqual(ids[f"{zone}-zone"]["actions"], actions)
            for name, prefix in ((f"{zone}-admin", f"S3_{zone.upper()}_ADMIN"),
                                 (f"{zone}-zone", f"S3_{zone.upper()}")):
                self.assertEqual(ids[name]["credentials"], [{
                    "accessKey": env[f"{prefix}_ACCESS_KEY"], "secretKey": env[f"{prefix}_SECRET_KEY"],
                }])

    def test_upgrade_preserves_public_port_and_retires_the_shared_admin(self):
        env_file = self.tmp / ".env"
        env_file.write_text(f"S3_ADMIN_ACCESS_KEY={secrets.token_hex(10)}\n"
                            f"S3_ADMIN_SECRET_KEY={secrets.token_hex(24)}\nS3_API_PORT=18334")
        r = self.render()
        self.assertEqual(r.returncode, 0, r.stderr)
        env = parse_env(env_file)
        self.assertEqual(env["S3_API_PORT"], "18334")
        self.assertEqual(env["S3_PRIVATE_API_PORT"], "")
        for zone in ("public", "private"):
            config = (self.tmp / ".generated" / f"s3-{zone}.json").read_text()
            self.assertNotIn(env["S3_ADMIN_ACCESS_KEY"], config)
            self.assertNotIn(env["S3_ADMIN_SECRET_KEY"], config)

    def test_identity_files_are_private_on_host_and_readable_by_container_users(self):
        r = self.render()
        self.assertEqual(r.returncode, 0, r.stderr)
        directory = self.tmp / ".generated"
        self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)
        self.assertEqual({p.name for p in directory.iterdir()}, {"s3-public.json", "s3-private.json"})
        for p in directory.iterdir():
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o644)

    def test_render_refuses_unusable_values(self):
        run_lib(self.tmp, "ensure_env")
        env_file = self.tmp / ".env"
        good = env_file.read_text(encoding="utf-8")
        env = parse_env(env_file)
        cases = {
            "shared bootstrap key": (env["S3_PRIVATE_ADMIN_ACCESS_KEY"], env["S3_PUBLIC_ADMIN_ACCESS_KEY"]),
            "same bucket twice": ("S3_PRIVATE_BUCKET=onjeon-private-contracts", "S3_PRIVATE_BUCKET=onjeon-raw-sources"),
            "quote in bucket name": ("S3_PRIVATE_BUCKET=onjeon-private-contracts", 'S3_PRIVATE_BUCKET=a"b'),
        }
        for label, (old, new) in cases.items():
            with self.subTest(label):
                env_file.write_text(good.replace(old, new), encoding="utf-8")
                self.assertNotEqual(self.render(ensure=False).returncode, 0)
                self.assertFalse((self.tmp / ".generated").exists())
        env_file.write_text(good.replace(parse_env(env_file)["S3_PUBLIC_SECRET_KEY"], "", 1), encoding="utf-8")
        self.assertNotEqual(self.render(ensure=False).returncode, 0, "empty secret must be refused")


class Scripts(unittest.TestCase):
    def test_shell_syntax(self):
        scripts = [p for p in COMPOSE.rglob("*.sh") if "tests" not in p.parts and ".generated" not in p.parts]
        self.assertGreaterEqual(len(scripts), 7)
        for p in scripts:
            r = subprocess.run(["bash", "-n", str(p)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f"{p.name}: {r.stderr}")

    @unittest.skipUnless(shutil.which("shellcheck"), "shellcheck not installed")
    def test_shellcheck(self):
        # Lint the entry scripts used by smoke. The component harnesses archive past runs.
        scripts = [str(p) for pattern in ("*.sh", "initdb/*.sh", "scripts/*.sh")
                   for p in COMPOSE.glob(pattern)]
        r = subprocess.run(["shellcheck", "-x", *scripts], capture_output=True, text=True, cwd=COMPOSE)
        self.assertEqual(r.returncode, 0, r.stdout)

    def test_entry_scripts_are_executable_and_strict(self):
        for name in ("up.sh", "down.sh", "smoke.sh", "initdb/10-zone.sh", "scripts/init-objects.sh", "scripts/check-objects.sh"):
            p = COMPOSE / name
            self.assertTrue(os.access(p, os.X_OK), f"{name} must be executable")
            self.assertRegex(p.read_text(encoding="utf-8"), r"(?m)^set -(euo pipefail|eu)$", name)

    def test_object_denials_require_the_expected_s3_error(self):
        text = read("scripts/check-objects.sh")
        helpers = "".join(re.findall(r"(?ms)^(expect_error\(\) \{.*?^\}\n|expect_denied\(\)[^\n]+\n)", text))
        script = (
            'set -eu\nfail=0\ns3api() { printf "%s\\n" "$1" >&2; return "$2"; }\n'
            + helpers
            + 'if [ "$1" = conditional ]; then\n'
            + '  expect_error "PreconditionFailed|412" label "$2" "$3"\n'
            + 'else\n  expect_denied label "$2" "$3"\nfi\nexit "$fail"\n'
        )

        def s3_error(code, message="test response"):
            return f"aws: [ERROR]: An error occurred ({code}) when calling the PutObject operation: {message}"

        for kind, error, exit_code, expected in (
            ("conditional", s3_error("PreconditionFailed"), 254, 0),
            ("conditional", s3_error("412"), 254, 0),
            ("conditional", s3_error("AccessDenied"), 254, 1),
            ("conditional", s3_error("InvalidRequest", "PreconditionFailed (412)"), 254, 1),
            ("conditional", s3_error("InvalidRequest", s3_error("PreconditionFailed")), 254, 1),
            ("conditional", s3_error("PreconditionFailed"), 0, 1),
            ("conditional", "Could not connect to the endpoint URL", 255, 1),
            ("denied", s3_error("AccessDenied"), 254, 0),
            ("denied", s3_error("Forbidden"), 254, 0),
            ("denied", s3_error("403"), 254, 0),
            ("denied", s3_error("PreconditionFailed"), 254, 1),
            ("denied", s3_error("InvalidAccessKeyId", "AccessDenied (403)"), 254, 1),
            ("denied", s3_error("AccessDenied"), 0, 1),
            ("denied", "Could not connect to the endpoint URL", 255, 1),
        ):
            with self.subTest(kind=kind, error=error, exit_code=exit_code):
                result = subprocess.run(
                    ["sh", "-c", script, "test", kind, error, str(exit_code)], capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

    def test_raw_probe_cleanup_only_deletes_synthetic_keys(self):
        with tempfile.TemporaryDirectory(prefix="onjeon-compose-aws-") as tmp:
            fake_aws = Path(tmp) / "aws"
            fake_aws.write_text('#!/bin/sh\nprintf "%s\\n" "$*" >&2\n', encoding="utf-8")
            fake_aws.chmod(0o755)
            env = dict(os.environ, PATH=f"{tmp}:{os.environ['PATH']}")
            prefix = ["sh", str(COMPOSE / "scripts/check-objects.sh"), "raw-cleanup", "raw-bucket"]
            key = "smoke/raw-0123456789abcdef01234567"
            result = subprocess.run([*prefix, key], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(
                result.stderr.splitlines(),
                [f"--cli-connect-timeout 5 --cli-read-timeout 30 s3api delete-object --bucket raw-bucket --key {key}{suffix}"
                 for suffix in ("", "-x")],
            )
            for invalid in ("existing/object", key[:-1], f"{key[:-1]}g", f"{key}\nother"):
                with self.subTest(key=invalid):
                    result = subprocess.run([*prefix, invalid], env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode, 1, result.stderr)
                    self.assertEqual(result.stderr, "")

    def test_object_scripts_bound_their_waiting(self):
        for name in ("scripts/init-objects.sh", "scripts/check-objects.sh"):
            self.assertIn("--cli-connect-timeout", read(name), name)

    def test_zone_init_script_does_not_exec_psql(self):
        # 이미지가 실행 비트 없는 .sh를 source할 수 있다. exec이면 이미지의 초기화 흐름이 끊긴다.
        self.assertNotRegex(read("initdb/10-zone.sh"), r"(?m)^\s*exec\b")

    def test_smoke_prefers_the_worktree_virtualenv_when_present(self):
        with tempfile.TemporaryDirectory(prefix="onjeon-compose-test-") as tmp:
            worktree = Path(tmp) / "worktree with spaces"
            compose = worktree / "infra" / "compose"
            compose.mkdir(parents=True)
            smoke = compose / "smoke.sh"
            shutil.copyfile(COMPOSE / "smoke.sh", smoke)

            bin_dir = Path(tmp) / "bin"
            bin_dir.mkdir()
            os.symlink(shutil.which("dirname"), bin_dir / "dirname")
            env = {"PATH": str(bin_dir), "ONJEON_SMOKE_STATIC_ONLY": "1"}
            venv_python = worktree / "target" / "compose-venv" / "bin" / "python"
            for interpreter, marker in ((bin_dir / "python3", "PATH"), (venv_python, "worktree")):
                with self.subTest(interpreter=marker):
                    interpreter.parent.mkdir(parents=True, exist_ok=True)
                    interpreter.write_text(f"#!/bin/sh\nprintf '%s\\n' '{marker}'\n", encoding="utf-8")
                    interpreter.chmod(0o755)
                    result = subprocess.run(
                        ["/bin/bash", str(smoke)], cwd=tmp, env=env, capture_output=True, text=True,
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines()[1], marker)
                    self.assertIn("LIVE: SKIPPED", result.stdout)

    def test_smoke_without_docker_fails_unless_static_only_is_requested(self):
        # 실제 기동 시험을 못 돌린 실행이 종료 코드 0(성공)으로 끝나면 안 된다.
        bin_dir = Path(tempfile.mkdtemp(prefix="onjeon-nodocker-"))
        self.addCleanup(shutil.rmtree, bin_dir, True)
        os.symlink(shutil.which("dirname"), bin_dir / "dirname")
        base = dict(os.environ, PATH=str(bin_dir), ONJEON_SMOKE_SKIP_STATIC="1")
        base.pop("ONJEON_SMOKE_STATIC_ONLY", None)
        run = lambda extra: subprocess.run(["/bin/bash", str(COMPOSE / "smoke.sh")], env=dict(base, **extra),
                                           capture_output=True, text=True)
        r = run({})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("LIVE: FAILED", r.stderr)
        self.assertNotIn("PASSED", r.stdout + r.stderr)
        r = run({"ONJEON_SMOKE_STATIC_ONLY": "1"})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("LIVE: SKIPPED", r.stdout)
        self.assertNotIn("PASSED", r.stdout)

    def test_smoke_negative_checks_do_not_pass_on_arbitrary_failure(self):
        text = read("smoke.sh")
        # 어떤 실패든 "ok"로 세는 도우미가 남아 있으면 안 된다(컨테이너가 죽어도 통과하는 시험이 된다).
        self.assertNotIn("check_not", text)
        self.assertIn("denied()", text)
        # 교차 영역 자격 증명 시험은 인증 실패 사유를, 앱 역할 권한 시험은 권한 거부 사유를 요구한다.
        self.assertRegex(text, r"denied \"공개 DB 자격으로 개인 DB에 들어갈 수 없다\(관리\)\" 'password authentication failed")
        self.assertRegex(text, r"denied \"앱 역할은 관리용 DB에 접속할 수 없다\(공개\)\" 'permission denied for database'")
        # 영역 간 도달 불가는 pg_isready의 "응답 없음"(종료 코드 2)만 인정한다. 0·1은 닿은 것이고 그 밖은 격리가 아닌 오류다.
        self.assertIn("unreachable()", text)
        self.assertRegex(text, r"(?m)^\s+2\) echo \"ok")
        self.assertRegex(text, r"(?m)^\s+0\|1\) echo \"FAIL")
        self.assertRegex(text, r"(?m)^\s+\*\) echo \"FAIL")
        self.assertRegex(text, r'unreachable "공개 DB 컨테이너에서 개인 DB 서버 주소에 닿지 않는다" dc exec -T db-public pg_isready')
        # 신원 파일은 비root 컨테이너 사용자로도 실제로 읽어 본다.
        self.assertIn("--user 65534:65534", text)
        self.assertIn("LIVE: PASSED", text)

    def test_smoke_helpers_reject_wrong_kinds_of_failure(self):
        # smoke.sh의 부정 검사 도우미를 그대로 떼어 가짜 명령으로 돌린다: 올바른 사유의 실패만 ok, 그 밖(다른 오류·성공·명령 없음)은 FAIL.
        text = read("smoke.sh")
        defs = "".join(re.findall(r"(?ms)^((?:denied|unreachable)\(\) \{.*?^\}\n)", text))
        self.assertIn("denied()", defs)
        self.assertIn("unreachable()", defs)

        def run(call):
            r = subprocess.run(["bash", "-c", f"fail=0\n{defs}\n{call}\necho fail=$fail"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stderr)
            return r.stdout

        self.assertIn("ok   a\nfail=0", run("denied a 'permission denied' sh -c 'echo permission denied for database >&2; exit 1'"))
        self.assertIn("FAIL b (거부 사유가 아닌 오류)\nfail=1", run("denied b 'permission denied' sh -c 'echo connection refused >&2; exit 2'"))
        self.assertIn("FAIL c (거부되지 않음)\nfail=1", run("denied c 'permission denied' sh -c 'echo permission denied; exit 0'"))
        self.assertIn("FAIL d (거부 사유가 아닌 오류)\nfail=1", run("denied d 'permission denied' no-such-command-onjeon"))
        self.assertIn("ok   e\nfail=0", run("unreachable e sh -c 'exit 2'"))
        for rc in (0, 1):
            self.assertIn(f"FAIL f (닿았다: pg_isready 종료 코드 {rc})\nfail=1", run(f"unreachable f sh -c 'exit {rc}'"))
        for rc in (3, 126, 127):
            self.assertIn(f"FAIL g (격리가 아닌 오류: 종료 코드 {rc})\nfail=1", run(f"unreachable g sh -c 'exit {rc}'"))
        self.assertIn("FAIL h (격리가 아닌 오류: 종료 코드 127)\nfail=1", run("unreachable h no-such-command-onjeon"))

    def test_private_log_check_requires_a_successful_search_with_no_matches(self):
        helper = re.search(r"(?ms)^no_log_match\(\) \{.*?^\}", read("smoke.sh")).group()
        for pattern, result in (("absent", 0), ("present", 1), ("[", 1)):
            with self.subTest(pattern=pattern):
                proc = subprocess.run(
                    ["bash", "-c", f"{helper}\nprv_log=present\nno_log_match \"$1\"", "test", pattern],
                    capture_output=True, text=True,
                )
                self.assertEqual(result, proc.returncode, proc.stderr)

    def test_down_refuses_unknown_option(self):
        r = subprocess.run(["bash", str(COMPOSE / "down.sh"), "--wipe"], capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
