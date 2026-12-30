"""Require the gateway's workspace SDK dependency test to run and pass."""
from pathlib import Path
import subprocess
import unittest


TEST_IDS = [
    ("provider_sdk_only_here", "GatewayTests.test_provider_sdk_only_here"),
]


class GatewayTests(unittest.TestCase):
    def test_provider_sdk_only_here(self):
        name = "provider_sdk_only_here"
        result = subprocess.run(
            ["cargo", "test", "--locked", "-p", "onjeon-ai-gateway", "--test", name,
             name, "--", "--exact", "--format", "pretty", "--color", "never"],
            cwd=Path(__file__).resolve().parents[3], capture_output=True, text=True,
        )
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        # Cargo exits successfully even if the exact filter matched no tests.
        self.assertEqual(result.stdout.splitlines().count(f"test {name} ... ok"), 1, result.stdout)
        self.assertRegex(result.stdout, r"(?m)^test result: ok\. 1 passed; 0 failed; 0 ignored;")
