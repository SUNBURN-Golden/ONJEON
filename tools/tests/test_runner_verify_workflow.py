"""Keep the full real-adapter suite wired to every CI pull request and push."""
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ".github/workflows/runner-verify.yml"
RUN_SUITE = "python3 -m unittest discover -s tools/daemon/runner_verify/tests -v"


def block(lines, heading):
    """Return the lines indented below a heading in the workflow's block layout."""
    start = lines.index(heading) + 1
    indent = len(heading) - len(heading.lstrip())
    end = next((i for i in range(start, len(lines))
                if len(lines[i]) - len(lines[i].lstrip()) <= indent), len(lines))
    return lines[start:end]


def workflow_lines(path):
    return [line for line in (ROOT / path).read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")]


class RunnerVerifyWorkflow(unittest.TestCase):
    def setUp(self):
        self.lines = workflow_lines(WORKFLOW)

    def test_triggers_match_ci_without_path_filters(self):
        triggers = block(self.lines, "on:")
        self.assertEqual(triggers, [
            "  push:",
            '    branches: [main, "claude/**"]',
            "  pull_request:",
        ])
        self.assertEqual(triggers, block(workflow_lines(".github/workflows/ci.yml"), "on:"))

    def test_runner_job_uses_full_discovery_and_blocks_on_failures(self):
        job = block(block(self.lines, "jobs:"), "  runner-verify:")
        self.assertIn("    runs-on: ubuntu-24.04", job)
        step = block(job, "      - name: Runner verification suite and static checks")
        self.assertIn(f"        run: {RUN_SUITE}", step)
        self.assertIn("          python-version-file: tools/ci/evidence-python-version.txt", job)
        self.assertEqual(block(block(job, "      - name: Python evidence environment"), "        run: |"), [
            "          python3 -m venv target/test-venv",
            "          source target/test-venv/bin/activate",
            "          python3 -m pip install --quiet -r tools/ci/requirements-evidence.txt",
        ])
        self.assertTrue(any("cargo fetch --manifest-path" in line and "--locked" in line
                            for line in job))
        self.assertNotRegex("\n".join(job), r"(?m)^ +(?:- )?(?:if|continue-on-error|needs|working-directory):")


if __name__ == "__main__":
    unittest.main()
