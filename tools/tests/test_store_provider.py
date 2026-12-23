"""S3-compatible store selection (Cloudflare R2 / loopback emulator) and copy verification.

S3 calls use botocore's Stubber or a loopback HTTP server (skipped when boto3 is not installed).
R2 uses region "auto", its own credentials, and automatic encryption at rest. Every put must
send If-None-Match: * and omit x-amz-server-side-encryption.
"""
import base64
import hashlib
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import r2_budget  # noqa: E402
import source_archive as sa  # noqa: E402
import verify_sources as vs  # noqa: E402

try:
    import boto3  # noqa: F401
    from botocore.stub import Stubber
    HAVE_BOTO = True
except ImportError:
    HAVE_BOTO = False


def boto_can_put_conditionally():
    model = boto3.client("s3", region_name="auto", aws_access_key_id="k", aws_secret_access_key="s").meta.service_model
    return "IfNoneMatch" in model.operation_model("PutObject").input_shape.members

R2 = "https://0123456789abcdef0123456789abcdef.r2.cloudflarestorage.com"
FAKE = {"R2_ACCESS_KEY_ID": "k" * 32, "R2_SECRET_ACCESS_KEY": "s" * 64}


class Provider(unittest.TestCase):
    def test_missing_endpoint_is_refused(self):
        for endpoint in (None, ""):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(SystemExit, "endpoint is required"):
                sa.provider_of(endpoint)

    def test_r2_endpoint_selects_r2(self):
        self.assertEqual(sa.provider_of(R2), "r2")

    def test_allowlisted_local_hosts_require_emulator_flag(self):
        for host in ("localhost", "LOCALHOST.", "127.0.0.1"):
            for scheme in ("http", "https"):
                with self.subTest(host=host, scheme=scheme):
                    endpoint = f"{scheme}://{host}:5000/"
                    with self.assertRaisesRegex(SystemExit, "--emulator"):
                        sa.provider_of(endpoint)
                    self.assertEqual(sa.provider_of(endpoint, emulator=True), "emulator")

    def test_explicit_aws_and_other_remote_endpoints_are_refused(self):
        for endpoint in ("https://s3.amazonaws.com", "https://s3.ap-northeast-2.amazonaws.com.",
                         "https://bucket.s3.us-east-1.amazonaws.com", "http://192.0.2.1:5000",
                         "https://example.invalid", "http://127.0.0.2:5000",
                         "http://127.0.0.1.:5000",
                         "http://localhost.example.invalid", "http://127.0.0.1.example.invalid"):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint"):
                sa.provider_of(endpoint, emulator=True)

    def test_malformed_or_non_http_endpoints_are_refused(self):
        for endpoint in ("localhost:5000", "//localhost:5000", "http://", "https://[broken",
                         "ftp://localhost", "file://127.0.0.1", "http://localhost..:5000", R2 + "..",
                         "http://localhost:65536", "http://localhost:invalid", "http://user@localhost:5000",
                         R2 + ":65536", R2.replace("https://", "https://user@")):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint"):
                sa.provider_of(endpoint, emulator=True)

    def test_backslash_in_authority_is_refused(self):
        for host in ("localhost", "127.0.0.1", "fixture.r2.cloudflarestorage.com"):
            endpoint = f"https://storage.invalid\\@{host}:5000/"
            with self.subTest(host=host), self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint"):
                sa.provider_of(endpoint, emulator=True)

    def test_r2_requires_https(self):
        for endpoint in (R2, R2 + ".", R2.upper() + ".:443/"):
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(SystemExit, "must be https"):
                sa.provider_of(endpoint.lower().replace("https", "http", 1), emulator=True)

    def test_r2_hostname_normalization(self):
        eu = R2.replace(".r2.", ".eu.r2.")
        for endpoint, normalized in ((R2 + ".", R2), (R2.upper() + ".", R2),
                                     (R2 + ".:443/", R2 + ":443/"),
                                     (R2 + ".:8443/path?query=value", R2 + ":8443/path?query=value"),
                                     (eu + ".", eu)):
            with self.subTest(endpoint=endpoint):
                self.assertEqual(sa._s3_endpoint(endpoint, emulator=True), ("r2", normalized))

    def test_lookalike_host_is_not_r2(self):
        for endpoint in ("https://x.r2.cloudflarestorage.com.evil.example",
                         "https://x.r2.cloudflarestorage.com.evil.example.",
                         "https://x.notr2.cloudflarestorage.com.",
                         "https://example.invalid/x.r2.cloudflarestorage.com.",
                         "https://example.invalid/?endpoint=" + R2 + "."):
            with self.subTest(endpoint=endpoint):
                with self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint"):
                    sa.provider_of(endpoint)


@unittest.skipUnless(HAVE_BOTO, "boto3 not installed")
class EndpointGate(unittest.TestCase):
    def test_remote_endpoint_is_refused_before_client_creation(self):
        for endpoint in ("https://s3.ap-northeast-2.amazonaws.com", "https://example.invalid",
                         "https://x.r2.cloudflarestorage.com.evil.example.",
                         "https://storage.invalid\\@localhost:5000/"):
            for from_env in (False, True):
                for active in (None, mock.Mock(meter=None, policy={"per_request": {"max_attempts": 3}})):
                    for ledger in (False, True):
                        with self.subTest(endpoint=endpoint, from_env=from_env,
                                          budget=active is not None, ledger=ledger), \
                                mock.patch.dict(os.environ, {"ONJEON_S3_ENDPOINT": endpoint}), \
                                mock.patch.object(r2_budget, "ACTIVE", active), \
                                mock.patch.object(boto3, "client") as client:
                            model = client.return_value.meta.service_model
                            model.operation_model.return_value.input_shape.members = {"IfNoneMatch": None}
                            with self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint") as cm:
                                sa.S3Store("s3://raw", None if from_env else endpoint, ledger=ledger, emulator=True)
                            self.assertNotIn(endpoint, str(cm.exception))
                            client.assert_not_called()

    def test_unset_or_empty_endpoint_is_refused_before_client_creation(self):
        for env in ({}, {"ONJEON_S3_ENDPOINT": ""}):
            for budget in (None, mock.Mock(meter=None, policy={"per_request": {"max_attempts": 3}})):
                for ledger in (False, True):
                    with self.subTest(env=env, budget=budget is not None, ledger=ledger), \
                            mock.patch.dict(os.environ, env, clear=True), \
                            mock.patch.object(r2_budget, "ACTIVE", None), \
                            mock.patch.object(boto3, "client", side_effect=AssertionError("unexpected client")):
                        with self.assertRaisesRegex(SystemExit, "endpoint is required"):
                            sa.S3Store("s3://raw", ledger=ledger, budget=budget)

    def test_archive_cli_cannot_open_aws_even_with_a_job(self):
        job = sa.ROOT / "infra/r2/jobs/initial-119.json"
        for endpoint, problem in (([], "endpoint is required"),
                                  (["--endpoint-url", "https://s3.amazonaws.com"], "unsupported S3 endpoint")):
            for job_args in ([], ["--job", str(job)]):
                with self.subTest(endpoint=endpoint, job=bool(job_args)), tempfile.TemporaryDirectory() as tmp:
                    report = Path(tmp) / "listing.json"
                    argv = ["source_archive.py", "--emulator", *endpoint, *job_args,
                            "listing", "--src", "s3://raw", "--out", str(report)]
                    with mock.patch.dict(os.environ, {"ONJEON_GATE_DIR": tmp}, clear=True), \
                            mock.patch.object(sys, "argv", argv), \
                            mock.patch.object(boto3, "client", side_effect=AssertionError("unexpected client")):
                        with self.assertRaisesRegex(SystemExit, problem):
                            sa.main()
                    self.assertFalse(report.exists())
                    self.assertIsNone(r2_budget.ACTIVE)

    def test_archive_and_verify_cli_refuse_remote_env_endpoint(self):
        for endpoint in ("https://s3.ap-northeast-2.amazonaws.com",
                         "https://storage.invalid\\@localhost:5000/"):
            with tempfile.TemporaryDirectory() as tmp:
                report = Path(tmp) / "report.json"
                commands = (
                    (sa.main, ["source_archive.py", "--emulator", "listing", "--src", "s3://raw", "--out", str(report)]),
                    (vs.main, ["verify_sources.py", "--emulator", "detect", "--raw", "s3://raw", "--out", tmp,
                               "--report", str(report)]),
                )
                for main, argv in commands:
                    with self.subTest(endpoint=endpoint, cli=argv[0]), \
                            mock.patch.dict(os.environ, {"ONJEON_S3_ENDPOINT": endpoint}, clear=True), \
                            mock.patch.object(sys, "argv", argv), \
                            mock.patch.object(vs.shutil, "which", return_value="pdftotext"), \
                            mock.patch.object(vs, "fetch", side_effect=AssertionError("unexpected fetch")), \
                            mock.patch.object(boto3, "client", side_effect=AssertionError("unexpected client")):
                        with self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint") as cm:
                            main()
                        self.assertNotIn(endpoint, str(cm.exception))
                    self.assertFalse(report.exists())

    def test_archive_cli_refuses_custom_endpoint_with_or_without_job(self):
        endpoint = "https://archive.storage.example.invalid"
        job = sa.ROOT / "infra/r2/jobs/initial-119.json"
        for from_env in (False, True):
            for job_args in ([], ["--job", str(job)]):
                with self.subTest(from_env=from_env, job=bool(job_args)), tempfile.TemporaryDirectory() as tmp:
                    env = {"ONJEON_GATE_DIR": tmp}
                    endpoint_args = []
                    if from_env:
                        env["ONJEON_S3_ENDPOINT"] = endpoint
                    else:
                        endpoint_args = ["--endpoint-url", endpoint]
                    report = Path(tmp) / "listing.json"
                    argv = ["source_archive.py", "--emulator", *endpoint_args, *job_args,
                            "listing", "--src", "s3://onjeon-raw-sources", "--out", str(report)]
                    with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(sys, "argv", argv), \
                            mock.patch.object(boto3, "client") as client, \
                            self.assertRaisesRegex(SystemExit, "unsupported S3 endpoint") as cm:
                        sa.main()
                    client.assert_not_called()
                    self.assertNotIn(endpoint, str(cm.exception))
                    self.assertFalse(report.exists())
                    self.assertIsNone(r2_budget.ACTIVE)

    def test_local_emulator_can_create_a_client_without_a_budget(self):
        for endpoint, expected in (
            ("http://localhost:5000", "http://127.0.0.1:5000"),
            ("http://127.0.0.1:5000", "http://127.0.0.1:5000"),
            ("https://LOCALHOST.:5000/s3/", "https://127.0.0.1:5000/s3/"),
            ("http://localhost", "http://127.0.0.1"),
        ):
            for from_env in (False, True):
                with self.subTest(endpoint=endpoint, from_env=from_env), \
                        mock.patch.dict(os.environ, {"ONJEON_S3_ENDPOINT": endpoint}), \
                        mock.patch.object(r2_budget, "ACTIVE", None), \
                        mock.patch.object(boto3, "client") as client:
                    model = client.return_value.meta.service_model
                    model.operation_model.return_value.input_shape.members = {"IfNoneMatch": None}
                    with self.assertRaisesRegex(SystemExit, "--emulator"):
                        sa.S3Store("s3://raw", None if from_env else endpoint)
                    client.assert_not_called()
                    st = sa.S3Store("s3://raw", None if from_env else endpoint, emulator=True)
                    self.assertEqual(st.provider, "emulator")
                    self.assertIsNone(st.meter)
                    self.assertEqual(client.call_args.kwargs["endpoint_url"], expected)

    def test_archive_and_verify_cli_require_opt_in_for_loopback(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "report.json"
            endpoint = "http://localhost.:5000"
            commands = (
                (sa.main, ["listing", "--src", "s3://raw", "--out", str(report)]),
                (vs.main, ["detect", "--raw", "s3://raw", "--out", tmp, "--report", str(report)]),
            )
            for main, args in commands:
                for from_env in (False, True):
                    with self.subTest(cli=main.__module__, from_env=from_env), \
                            mock.patch.dict(os.environ, {"ONJEON_S3_ENDPOINT": endpoint} if from_env else {}, clear=True), \
                            mock.patch.object(r2_budget, "ACTIVE", None), \
                            mock.patch.object(vs.shutil, "which", return_value="pdftotext"), \
                            mock.patch.object(vs, "rows", return_value=[]), \
                            mock.patch.object(vs, "tool_version", return_value=None), \
                            mock.patch.object(boto3, "client") as client, redirect_stdout(io.StringIO()):
                        endpoint_args = [] if from_env else ["--endpoint-url", endpoint]
                        with mock.patch.object(sys, "argv", ["tool", *endpoint_args, *args]):
                            with self.assertRaisesRegex(SystemExit, "--emulator"):
                                main()
                        client.assert_not_called()
                        self.assertFalse(report.exists())

                        client.return_value.meta.service_model.operation_model.return_value.input_shape.members = {
                            "IfNoneMatch": None,
                        }
                        client.return_value.list_objects_v2.return_value = {"Contents": []}
                        with mock.patch.object(sys, "argv", ["tool", "--emulator", *endpoint_args, *args]):
                            self.assertEqual(main(), 0)
                        client.assert_called_once()
                        self.assertEqual(client.call_args.kwargs["endpoint_url"], "http://127.0.0.1:5000")
                        doc = json.loads(report.read_text())
                        if main is vs.main:
                            self.assertEqual(doc["source"], "emulator:raw")
                        else:
                            self.assertEqual(doc["objects"], {})
                        report.unlink()

    def test_emulator_uses_loopback_with_proxy_and_virtual_host_configured(self):
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "aws-config"
            config.write_text("[default]\ns3 =\n    addressing_style = virtual\n", encoding="utf-8")
            env = {"AWS_CONFIG_FILE": str(config), "AWS_ACCESS_KEY_ID": "fixture",
                   "AWS_SECRET_ACCESS_KEY": "fixture", "AWS_EC2_METADATA_DISABLED": "true",
                   "HTTP_PROXY": "http://proxy.example.invalid:8080",
                   "HTTPS_PROXY": "http://proxy.example.invalid:8080"}
            with mock.patch.dict(os.environ, env, clear=True), \
                    mock.patch.object(r2_budget, "ACTIVE", None), \
                    mock.patch.object(boto3, "client", side_effect=boto3.session.Session().client):
                for scheme in ("http", "https"):
                    endpoint = f"{scheme}://localhost.:5000"
                    with self.subTest(endpoint=endpoint):
                        st = sa.S3Store("s3://raw", endpoint, emulator=True)
                        self.addCleanup(st.s3.close)
                        url = st.s3.generate_presigned_url(
                            "get_object", Params={"Bucket": "raw", "Key": "fixture"})
                        self.assertEqual(url.split("?", 1)[0], f"{scheme}://127.0.0.1:5000/raw/fixture")
                        self.assertIsNone(st.s3._endpoint.http_session._proxy_config.proxy_url_for(url))

    def test_emulator_connects_without_resolving_localhost_aliases(self):
        from s3_stub import S3Stub

        stub = S3Stub()
        self.addCleanup(stub.stop)
        stub.objects[("raw", "fixture")] = b"loopback only"
        getaddrinfo = socket.getaddrinfo

        def resolve_loopback_only(host, *args, **kwargs):
            self.assertEqual(host, "127.0.0.1")  # fail before the resolver can look up a hostname
            return getaddrinfo(host, *args, **kwargs)

        env = {"AWS_ACCESS_KEY_ID": "fixture", "AWS_SECRET_ACCESS_KEY": "fixture",
               "AWS_EC2_METADATA_DISABLED": "true"}
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch.object(r2_budget, "ACTIVE", None), \
                mock.patch.object(boto3, "client", side_effect=boto3.session.Session().client), \
                mock.patch.object(socket, "getaddrinfo", side_effect=resolve_loopback_only) as resolve:
            for host in ("localhost.", "localhost", "127.0.0.1"):
                with self.subTest(host=host):
                    resolve.reset_mock()
                    st = sa.S3Store("s3://raw", stub.endpoint.replace("127.0.0.1", host), emulator=True)
                    self.addCleanup(st.s3.close)
                    self.assertEqual(st.get("fixture"), b"loopback only")
                    resolve.assert_called()


@unittest.skipUnless(HAVE_BOTO, "boto3 not installed")
class OldBotocore(unittest.TestCase):
    def test_store_refuses_to_write_without_conditional_put(self):
        if boto_can_put_conditionally():
            self.skipTest("installed botocore supports If-None-Match")
        r2_budget.ACTIVE = mock.Mock(meter=None, policy={"per_request": {"max_attempts": 3}})
        try:
            with mock.patch.dict(os.environ, FAKE, clear=False):
                with self.assertRaises(SystemExit) as cm:
                    sa.S3Store("s3://onjeon-raw-sources", R2)
        finally:
            r2_budget.ACTIVE = None
        self.assertIn("If-None-Match", str(cm.exception))


@unittest.skipUnless(HAVE_BOTO and boto_can_put_conditionally(), "boto3 missing or older than 1.35")
class R2Store(unittest.TestCase):
    """Request parameters only: a budget session without a meter (limits are tested in test_r2_budget)."""

    def setUp(self):
        r2_budget.ACTIVE = mock.Mock(meter=None, policy={"per_request": {"max_attempts": 3}})

    def tearDown(self):
        r2_budget.ACTIVE = None

    def store(self, endpoint=R2, env=FAKE):
        with mock.patch.dict(os.environ, env, clear=False):
            return sa.S3Store("s3://onjeon-raw-sources", endpoint)

    def test_no_budget_session_sends_nothing(self):
        r2_budget.ACTIVE = None
        for endpoint in (R2, R2 + ".", R2.upper() + ".:443/"):
            for from_env in (False, True):
                with self.subTest(endpoint=endpoint, from_env=from_env), \
                        mock.patch.dict(os.environ, {**FAKE, "ONJEON_S3_ENDPOINT": endpoint}), \
                        mock.patch.object(boto3, "client") as client:
                    with self.assertRaisesRegex(SystemExit, "r2 access needs a budget job"):
                        sa.S3Store("s3://onjeon-raw-sources", None if from_env else endpoint, emulator=True)
                    client.assert_not_called()

    def test_missing_r2_credentials_never_fall_back_to_aws_chain(self):
        env = {k: "" for k in FAKE}
        for endpoint in (R2, R2 + "."):
            with self.subTest(endpoint=endpoint), mock.patch.dict(os.environ, env, clear=False), \
                    mock.patch.object(boto3, "client") as client:
                with self.assertRaisesRegex(SystemExit, "R2 endpoint selected but"):
                    sa.S3Store("s3://onjeon-raw-sources", endpoint)
                client.assert_not_called()

    def test_endpoint_from_environment(self):
        for endpoint in (R2, R2.upper() + ".:443/"):
            with self.subTest(endpoint=endpoint), \
                    mock.patch.dict(os.environ, {**FAKE, "ONJEON_S3_ENDPOINT": endpoint}, clear=False):
                st = sa.S3Store("s3://onjeon-raw-sources")
                self.assertEqual(st.provider, "r2")
                self.assertEqual(st.s3.meta.region_name, "auto")

    def test_r2_put_is_conditional_and_has_no_sse_header(self):
        expected = {"Bucket": "onjeon-raw-sources", "Key": "k", "Body": b"x", "ContentType": "text/plain",
                    "IfNoneMatch": "*", "ChecksumSHA256": base64.b64encode(hashlib.sha256(b"x").digest()).decode()}
        for endpoint in (R2, R2 + "."):
            with self.subTest(endpoint=endpoint):
                st = self.store(endpoint)
                self.assertEqual(st.s3.meta.endpoint_url, R2)
                with Stubber(st.s3) as stub:
                    stub.add_response("put_object", {}, expected)
                    st.put_new("k", b"x", "text/plain")
                    stub.assert_no_pending_responses()

    def head_absent(self, stub):
        stub.add_client_error("head_object", service_error_code="404", http_status_code=404)

    def test_stored_checksum_decides_without_sending_bytes(self):
        st = self.store()
        same = base64.b64encode(hashlib.sha256(b"x").digest()).decode()
        with Stubber(st.s3) as stub:
            stub.add_response("head_object", {"ChecksumSHA256": same},
                              {"Bucket": "onjeon-raw-sources", "Key": "k", "ChecksumMode": "ENABLED"})
            self.assertEqual(sa.put_once(st, "k", b"x", "text/plain"), "already_present")
            stub.add_response("head_object", {"ChecksumSHA256": same},
                              {"Bucket": "onjeon-raw-sources", "Key": "k", "ChecksumMode": "ENABLED"})
            with self.assertRaises(sa.Conflict):
                sa.put_once(st, "k", b"y", "text/plain")
            stub.assert_no_pending_responses()  # no put_object was sent

    def test_existing_key_without_checksum_is_compared_by_download_not_reuploaded(self):
        st = self.store()
        with Stubber(st.s3) as stub:
            stub.add_response("head_object", {}, {"Bucket": "onjeon-raw-sources", "Key": "k", "ChecksumMode": "ENABLED"})
            stub.add_response("get_object", {"Body": io.BytesIO(b"x")}, {"Bucket": "onjeon-raw-sources", "Key": "k"})
            self.assertEqual(sa.put_once(st, "k", b"x", "text/plain"), "already_present")
            stub.assert_no_pending_responses()

    def test_412_is_exists_and_put_once_compares_bytes(self):
        st = self.store()
        with Stubber(st.s3) as stub:
            self.head_absent(stub)
            stub.add_client_error("put_object", service_error_code="PreconditionFailed", http_status_code=412)
            stub.add_response("get_object", {"Body": io.BytesIO(b"x")}, {"Bucket": "onjeon-raw-sources", "Key": "k"})
            self.assertEqual(sa.put_once(st, "k", b"x", "text/plain"), "already_present")
            self.head_absent(stub)
            stub.add_client_error("put_object", service_error_code="PreconditionFailed", http_status_code=412)
            stub.add_response("get_object", {"Body": io.BytesIO(b"old")}, {"Bucket": "onjeon-raw-sources", "Key": "k"})
            with self.assertRaises(sa.Conflict):
                sa.put_once(st, "k", b"new", "text/plain")

    def test_other_errors_are_not_treated_as_exists(self):
        st = self.store()
        with Stubber(st.s3) as stub:
            stub.add_client_error("put_object", service_error_code="NotImplemented", http_status_code=501)
            with self.assertRaises(Exception) as cm:
                st.put_new("k", b"x", "text/plain")
            self.assertNotIsInstance(cm.exception, sa.Exists)


class VerifyCopy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.src_url, self.dst_url = f"file://{root}/src", f"file://{root}/dst"
        self.src, self.dst = sa.store(self.src_url), sa.store(self.dst_url)
        body = b"original"
        self.okey = sa.object_key(hashlib.sha256(body).hexdigest())
        for st in (self.src, self.dst):
            st.put_new(self.okey, body, "application/pdf")
            st.put_new("observations/s/1.json", b"{}", "application/json")

    def tearDown(self):
        self.tmp.cleanup()

    def run_cmd(self, allow_extra=False):
        rep = Path(self.tmp.name) / "r.json"
        a = mock.Mock(src=self.src_url, dst=self.dst_url, report=str(rep), endpoint_url=None, expected=None, allow_extra=allow_extra)
        with redirect_stdout(io.StringIO()):
            code = sa.cmd_verify_copy(a)
        return code, json.loads(rep.read_text())

    def test_identical(self):
        code, r = self.run_cmd()
        self.assertEqual((code, r["summary"]), (0, {"byte_identical": 2}))

    def test_missing_in_destination_fails(self):
        self.src.put_new("observations/s/2.json", b"{}", "application/json")
        code, r = self.run_cmd()
        self.assertEqual(code, 1)
        self.assertEqual(r["summary"].get("missing"), 1)

    def test_changed_bytes_fail(self):
        (Path(self.tmp.name) / "dst/observations/s/1.json").write_bytes(b"{\"x\":1}")
        code, r = self.run_cmd()
        self.assertEqual(code, 1)
        self.assertEqual(r["summary"].get("hash_mismatch"), 1)

    def test_extra_in_destination_fails(self):
        self.dst.put_new("observations/s/9.json", b"{}", "application/json")
        code, r = self.run_cmd()
        self.assertEqual(r["extra_in_destination"], ["observations/s/9.json"])
        self.assertEqual(r["summary"], {"byte_identical": 2, "extra_in_destination": 1})
        self.assertEqual(code, 1)  # a leaked object in the bucket is not a verified copy

    def test_extra_in_destination_allowed_with_flag(self):
        self.dst.put_new("observations/s/9.json", b"{}", "application/json")
        code, r = self.run_cmd(allow_extra=True)
        self.assertEqual(r["extra_in_destination"], ["observations/s/9.json"])  # still reported
        self.assertEqual(code, 0)

    def test_allow_extra_does_not_mask_missing(self):
        self.src.put_new("observations/s/2.json", b"{}", "application/json")
        self.dst.put_new("observations/s/9.json", b"{}", "application/json")
        self.assertEqual(self.run_cmd(allow_extra=True)[0], 1)

    def test_cli_flag_parses(self):
        argv = ["source_archive.py", "verify-copy", "--expected", "x.json", "--dst", "file:///d"]
        for extra, want in (([], False), (["--allow-extra"], True)):
            with mock.patch("sys.argv", argv + extra), mock.patch.object(sa, "with_budget", lambda j, e, fn, **kw: fn()), \
                    mock.patch.object(sa, "run") as run:
                sa.main()
            self.assertEqual(run.call_args.args[0].allow_extra, want)

    def test_pinned_listing_without_source_store(self):
        lst = Path(self.tmp.name) / "listing.json"
        with redirect_stdout(io.StringIO()):
            sa.cmd_listing(mock.Mock(src=self.src_url, out=str(lst), endpoint_url=None))
        rep = Path(self.tmp.name) / "r.json"
        a = mock.Mock(src=None, expected=str(lst), dst=self.dst_url, report=str(rep), endpoint_url=None, allow_extra=False)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sa.cmd_verify_copy(a), 0)
        (Path(self.tmp.name) / "dst/observations/s/1.json").write_bytes(b"[]")
        with redirect_stdout(io.StringIO()):
            self.assertEqual(sa.cmd_verify_copy(a), 1)


if __name__ == "__main__":
    unittest.main()
