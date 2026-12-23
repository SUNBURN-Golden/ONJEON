#!/usr/bin/env python3
"""Fail-closed contract for the code-CI gates that protect contracts and toolchains.

Audit 9 finding: additive-only vocabulary changes were not enforced in CI, a
generator change that emits non-compiling TypeScript/Dart could pass CI, and the
Compose and runner_verify suites were not wired to pull requests. Those gates now
exist, but nothing failed when a step was deleted, conditioned away or changed to
skip a missing language. This checker reads the workflow files only (nothing is
built or fetched) and enforces:

  CI-TRIGGER-PR      ci.yml and runner-verify.yml trigger on pull_request
  CI-COMPOSE-TESTS   ci.yml runs `infra/compose/tests` unconditionally
  CI-VOCAB-ADDITIVE  ci.yml runs `vocab_check.py --additive-since` with a baseline
                     taken from the pull-request base (or the origin/main merge
                     base for a first push), and fails closed on a bad SHA
  CI-TOOLCHAINS      ci.yml runs build_check.sh under ONJ_REQUIRE_TOOLCHAINS=1,
                     installs TypeScript (Node) and the Dart SDK, and verifies both
  CI-RUNNER-VERIFY   runner-verify.yml runs the full runner_verify suite
  CI-GATE-CONDITIONAL no required gate has `if:`, `continue-on-error:` or `needs:`
  CI-CONTRACT-INVOKED ci.yml runs this checker, so the other rules are live

A pass says the workflow *requires* these gates. It does not prove that the
workflows ran on GitHub, that the languages compiled on this machine, or that the
suites passed. Their execution logs are separate evidence.

Usage:
  python3 -I tools/ci/check_ci_contract.py [--root DIR]
  python3 -I tools/ci/check_ci_contract.py --selftest
Exit: 0 clean, 1 findings (including unreadable workflow input), 2 usage.
"""
import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C  # noqa: E402

CI = ".github/workflows/ci.yml"
RUNNER = ".github/workflows/runner-verify.yml"
SELF_WIRED = "tools/ci/check_ci_contract.py"

STEP_RE = re.compile(r"^      - (?:name|uses): (.*)$")
STEP_FIELD_RE = re.compile(r"^        (if|continue-on-error|needs):")
JOB_FIELD_RE = re.compile(r"^    (if|continue-on-error):")


def triggers(text):
    """Trigger keys directly under the top-level `on:` mapping."""
    lines = text.splitlines()
    try:
        start = next(i for i, line in enumerate(lines) if line.rstrip() == "on:")
    except StopIteration:
        return set()
    out = set()
    for line in lines[start + 1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if indent == 0:
            break
        if indent == 2 and line.rstrip().endswith(":"):
            out.add(line.strip().split(":", 1)[0])
    return out


def steps(text):
    """Return (name, block_lines) for every step in the workflow."""
    lines = text.splitlines()
    out = []
    for i, line in enumerate(lines):
        match = STEP_RE.match(line)
        if not match:
            continue
        end = i + 1
        while end < len(lines):
            nxt = lines[end]
            if STEP_RE.match(nxt) or (nxt.strip() and len(nxt) - len(nxt.lstrip()) <= 4):
                break
            end += 1
        out.append((match.group(1).strip(), lines[i:end]))
    return out


def job(text, name):
    lines = text.splitlines()
    heading = f"  {name}:"
    try:
        start = lines.index(heading)
    except ValueError:
        return []
    end = start + 1
    while end < len(lines):
        line = lines[end]
        if line.strip() and not line.lstrip().startswith("#"):
            indent = len(line) - len(line.lstrip())
            if indent <= 2:
                break
        end += 1
    return lines[start:end]


def conditional(block):
    """True when a step can be skipped or softened."""
    return any(STEP_FIELD_RE.match(line) for line in block)


def run_text(block):
    return "\n".join(block)


def _find(step_list, needle):
    return [(name, block) for name, block in step_list if needle in run_text(block)]


def check(root):
    findings = []

    def finding(rule, rel, message):
        findings.append(C.Finding(rule, rel, 0, message))

    ci_rel = Path(root) / CI
    rv_rel = Path(root) / RUNNER
    ci_text, rv_text = None, None
    try:
        ci_text = ci_rel.read_text(encoding="utf-8")
    except OSError as exc:
        finding("CI-READ", CI, f"cannot read workflow: {exc}")
    try:
        rv_text = rv_rel.read_text(encoding="utf-8")
    except OSError as exc:
        finding("CI-READ", RUNNER, f"cannot read workflow: {exc}")
    if ci_text is None and rv_text is None:
        return findings

    if ci_text is not None and "pull_request" not in triggers(ci_text):
        finding("CI-TRIGGER-PR", CI, "ci.yml does not trigger on pull_request")
    if rv_text is not None and "pull_request" not in triggers(rv_text):
        finding("CI-TRIGGER-PR", RUNNER, "runner-verify.yml does not trigger on pull_request")

    if ci_text is not None:
        ci_steps = steps(ci_text)

        compose = _find(ci_steps, "discover -s infra/compose/tests")
        if not compose:
            finding("CI-COMPOSE-TESTS", CI, "no step runs `unittest discover -s infra/compose/tests`")
        for name, block in compose:
            if conditional(block):
                finding("CI-GATE-CONDITIONAL", CI,
                        f"Compose tests step `{name}` can be skipped or softened")

        vocab = _find(ci_steps, "vocab_check.py --additive-since")
        if not vocab:
            finding("CI-VOCAB-ADDITIVE", CI,
                    "no step runs `vocab_check.py --additive-since`")
        for name, block in vocab:
            text = run_text(block)
            if "github.event.pull_request.base.sha" not in text:
                finding("CI-VOCAB-ADDITIVE", CI,
                        f"vocabulary step `{name}` does not use the pull-request base")
            if "git show" not in text or "vocab_baseline" not in text:
                finding("CI-VOCAB-ADDITIVE", CI,
                        f"vocabulary step `{name}` does not materialize the base vocabulary")
            if not re.search(r"\[\[\s*\"\$VOCABULARY_BASE_SHA\"\s*=~", text):
                finding("CI-VOCAB-ADDITIVE", CI,
                        f"vocabulary step `{name}` does not fail closed on a malformed base SHA")
            if "git merge-base" not in text:
                finding("CI-VOCAB-ADDITIVE", CI,
                        f"vocabulary step `{name}` has no origin/main fallback for a new branch")
            if conditional(block):
                finding("CI-GATE-CONDITIONAL", CI,
                        f"vocabulary step `{name}` can be skipped or softened")

        tool = [item for item in _find(ci_steps, "build_check.sh")
                if "ONJ_REQUIRE_TOOLCHAINS" in run_text(item[1])]
        if not tool:
            finding("CI-TOOLCHAINS", CI,
                    "no step runs build_check.sh with ONJ_REQUIRE_TOOLCHAINS=1")
        for name, block in tool:
            text = run_text(block)
            if 'ONJ_REQUIRE_TOOLCHAINS: "1"' not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not set ONJ_REQUIRE_TOOLCHAINS=1")
            if "typescript@" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not install the TypeScript compiler")
            if "dartsdk" not in text and "dart-archive" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not provision the Dart SDK")
            if "unzip" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not unpack the Dart SDK")
            if "sha256sum --check" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not pin the Dart archive hash")
            if "bash packages/schemas/codegen/build_check.sh" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not execute build_check.sh")
            if "node --version" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not verify the Node runtime")
            if "dart --version" not in text:
                finding("CI-TOOLCHAINS", CI,
                        f"contract step `{name}` does not verify the Dart SDK")
            if conditional(block):
                finding("CI-GATE-CONDITIONAL", CI,
                        f"contract step `{name}` can be skipped or softened")

        wired = _find(ci_steps, SELF_WIRED)
        if not wired:
            finding("CI-CONTRACT-INVOKED", CI,
                    f"no step runs {SELF_WIRED}, so this contract is not enforced")
        for name, block in wired:
            if conditional(block):
                finding("CI-GATE-CONDITIONAL", CI,
                        f"contract checker step `{name}` can be skipped or softened")

        for job_name in ("rules-engine", "compose-smoke", "design-specs"):
            if any(JOB_FIELD_RE.match(line) for line in job(ci_text, job_name)):
                finding("CI-GATE-CONDITIONAL", CI,
                        f"job `{job_name}` has `if:` or `continue-on-error:`")

    if rv_text is not None:
        runner_steps = steps(rv_text)
        suite = _find(runner_steps, "discover -s tools/daemon/runner_verify/tests")
        if not suite:
            finding("CI-RUNNER-VERIFY", RUNNER,
                    "no step runs the full tools/daemon/runner_verify/tests suite")
        for name, block in suite:
            if conditional(block):
                finding("CI-GATE-CONDITIONAL", RUNNER,
                        f"runner_verify step `{name}` can be skipped or softened")

    return findings


CLEAN_CI = """name: ci
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  rules-engine:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
      - name: CI contract and tool gates
        run: |
          python3 -I tools/ci/check_ci_contract.py --selftest
          python3 -I tools/ci/check_ci_contract.py
      - name: Local Compose policy and probe regressions
        run: python3 -I -m unittest discover -s infra/compose/tests -v
      - name: Vocabulary (additive changes, generated doc, deprecated names, registry CSVs)
        env:
          VOCABULARY_BASE_SHA: ${{ github.event.pull_request.base.sha || github.event.before }}
        shell: bash
        run: |
          [[ "$VOCABULARY_BASE_SHA" =~ ^[0-9a-f]{40}$ ]]
          vocab_base_sha="$VOCABULARY_BASE_SHA"
          if [[ "$vocab_base_sha" == 0000000000000000000000000000000000000000 ]]; then
            vocab_base_sha=$(git merge-base HEAD refs/remotes/origin/main)
          fi
          vocab_baseline="$RUNNER_TEMP/vocabulary-base.json"
          git show "$vocab_base_sha:packages/schemas/vocabulary.json" > "$vocab_baseline"
          python3 tools/vocab_check.py --additive-since "$vocab_baseline"
      - name: Generated contract builds and previous tagged client compatibility
        env:
          ONJ_COMPAT_ALL_CLIENTS: "1"
          ONJ_REQUIRE_TOOLCHAINS: "1"
        shell: bash
        run: |
          npm install --prefix "$contract_tools" --no-save typescript@5.9.3
          dart_zip="$contract_tools/dartsdk-linux-x64-release.zip"
          echo "00  $dart_zip" | sha256sum --check
          unzip -q "$dart_zip" -d "$contract_tools"
          export PATH="$contract_tools/node_modules/.bin:$contract_tools/dart-sdk/bin:$PATH"
          node --version
          dart --version
          bash packages/schemas/codegen/build_check.sh
"""

CLEAN_RUNNER = """name: runner-verify
on:
  push:
    branches: [main]
  pull_request:
permissions:
  contents: read
jobs:
  runner-verify:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@11d5960a326750d5838078e36cf38b85af677262
        with:
          persist-credentials: false
      - name: Runner verification suite and static checks
        run: python3 -m unittest discover -s tools/daemon/runner_verify/tests -v
"""


def selftest():
    """Every rule is planted once; the clean pair must produce no findings."""
    cases = [
        ("clean", {CI: CLEAN_CI, RUNNER: CLEAN_RUNNER}, None),
        ("ci no pull_request", {CI: CLEAN_CI.replace("  pull_request:\n", "", 1),
                                RUNNER: CLEAN_RUNNER}, "CI-TRIGGER-PR"),
        ("runner no pull_request", {CI: CLEAN_CI,
                                    RUNNER: CLEAN_RUNNER.replace("  pull_request:\n", "", 1)},
         "CI-TRIGGER-PR"),
        ("compose step removed", {CI: CLEAN_CI.replace(
            "      - name: Local Compose policy and probe regressions\n"
            "        run: python3 -I -m unittest discover -s infra/compose/tests -v\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-COMPOSE-TESTS"),
        ("compose step conditional", {CI: CLEAN_CI.replace(
            "      - name: Local Compose policy and probe regressions\n",
            "      - name: Local Compose policy and probe regressions\n"
            "        if: github.event_name == 'push'\n", 1),
            RUNNER: CLEAN_RUNNER}, "CI-GATE-CONDITIONAL"),
        ("additive comparison removed", {CI: CLEAN_CI.replace(
            "python3 tools/vocab_check.py --additive-since", "python3 tools/vocab_check.py", 1),
            RUNNER: CLEAN_RUNNER}, "CI-VOCAB-ADDITIVE"),
        ("pr base not used", {CI: CLEAN_CI.replace(
            "github.event.pull_request.base.sha || github.event.before", "github.event.before", 1),
            RUNNER: CLEAN_RUNNER}, "CI-VOCAB-ADDITIVE"),
        ("no merge-base fallback", {CI: CLEAN_CI.replace(
            "            vocab_base_sha=$(git merge-base HEAD refs/remotes/origin/main)\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-VOCAB-ADDITIVE"),
        ("require toolchains removed", {CI: CLEAN_CI.replace(
            '          ONJ_REQUIRE_TOOLCHAINS: "1"\n', "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("typescript install removed", {CI: CLEAN_CI.replace(
            "          npm install --prefix \"$contract_tools\" --no-save typescript@5.9.3\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("dart sdk removed", {CI: CLEAN_CI.replace(
            "          dart_zip=\"$contract_tools/dartsdk-linux-x64-release.zip\"\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("build_check removed", {CI: CLEAN_CI.replace(
            "          bash packages/schemas/codegen/build_check.sh\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("build_check call disabled", {CI: CLEAN_CI.replace(
            "          bash packages/schemas/codegen/build_check.sh\n",
            "          echo packages/schemas/codegen/build_check.sh\n", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("dart sdk not unpacked", {CI: CLEAN_CI.replace(
            "          unzip -q \"$dart_zip\" -d \"$contract_tools\"\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("node check removed", {CI: CLEAN_CI.replace("          node --version\n", "", 1),
                                 RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("dart check removed", {CI: CLEAN_CI.replace("          dart --version\n", "", 1),
                                 RUNNER: CLEAN_RUNNER}, "CI-TOOLCHAINS"),
        ("runner suite removed", {CI: CLEAN_CI, RUNNER: CLEAN_RUNNER.replace(
            "        run: python3 -m unittest discover -s tools/daemon/runner_verify/tests -v\n", "", 1)},
         "CI-RUNNER-VERIFY"),
        ("runner suite conditional", {CI: CLEAN_CI, RUNNER: CLEAN_RUNNER.replace(
            "      - name: Runner verification suite and static checks\n",
            "      - name: Runner verification suite and static checks\n"
            "        continue-on-error: true\n", 1)},
         "CI-GATE-CONDITIONAL"),
        ("self wiring removed", {CI: CLEAN_CI.replace(
            "      - name: CI contract and tool gates\n"
            "        run: |\n"
            "          python3 -I tools/ci/check_ci_contract.py --selftest\n"
            "          python3 -I tools/ci/check_ci_contract.py\n", "", 1),
            RUNNER: CLEAN_RUNNER}, "CI-CONTRACT-INVOKED"),
    ]
    return C.run_selftest("check_ci_contract", cases, check)


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=str(C.ROOT), help="repository root")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv)
    if args.selftest:
        return selftest()
    findings = check(Path(args.root))
    return C.report(findings, "all required CI gates are wired and fail closed",
                    "check_ci_contract")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
