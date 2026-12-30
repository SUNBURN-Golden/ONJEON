#!/usr/bin/env python3
"""Guard that the task contract requires real product builds and a real rehearsal deploy.

Audit 9 finding: the plan could be "complete" with only unit/widget tests. Nothing
required `next build`, `flutter build`, or a deployment, and T-OP-07 was a synthetic
rehearsal whose only write grant was `docs/rehearsal/**`.

This checker reads tasks.json only (nothing is built or deployed) and enforces:

  BUILD-WEB        web-static/web-coverage/web-releases/web-legal acceptance and the
                   T-WB-01 test command include a real `next build`, and a completion
                   criterion requires its build artifacts
  BUILD-MOBILE     entry-points/screen-states acceptance and T-MB-03 include a real
                   `flutter build`, and a completion criterion requires its app bundle
  DEPLOY-REHEARSAL a rehearsal-environment task (feature `rehearsal`, other than
                   T-OP-07) deploys to a rehearsal environment from real build
                   artifacts, T-OP-07 depends on it and consumes its scripts, and
                   T-OP-07's completion criteria require the deployed environment

A pass says the plan *requires* real builds and a rehearsal deploy. It does not say
any build or deployment happened, and it does not replace their execution logs.

Usage:
  python3 -I tools/ci/check_build_evidence.py [--root DIR] [--tasks FILE]
  python3 -I tools/ci/check_build_evidence.py --selftest
Exit: 0 clean, 1 findings, 2 usage or unreadable input.
"""
import argparse
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C  # noqa: E402

DEFAULT_TASKS = "docs/blueprint/proposals/설계검토_결과/tasks.json"
WEB_FEATURES = ("web-static", "web-coverage", "web-releases", "web-legal")
MOBILE_FEATURES = ("entry-points", "screen-states")
WEB_TASK = "T-WB-01"
MOBILE_TASK = "T-MB-03"
ENVIRONMENT_TASK = "T-OP-11"
REHEARSAL_TASK = "T-OP-07"
REHEARSAL_SCRIPTS = "path:tools/rehearsal/**"
REHEARSAL_INFRA = "path:infra/rehearsal/**"


def _contains(values, *needles):
    return any(all(needle in str(value) for needle in needles) for value in values or [])


def check(registry, rel="tasks.json"):
    tasks = {task["id"]: task for task in registry.get("tasks", [])}
    features = {feature["id"]: feature for feature in registry.get("feature_registry", [])}
    out = []

    def finding(rule, message):
        out.append(C.Finding(rule, rel, 0, message))

    # Real web build on the feature rows that claim a deployable rendering.
    for fid in WEB_FEATURES:
        feature = features.get(fid)
        if not feature:
            finding("BUILD-WEB", f"feature {fid} is missing")
        elif not _contains(feature.get("acceptance_tests"), "next build"):
            finding("BUILD-WEB", f"feature {fid} acceptance does not require `next build`")
    web = tasks.get(WEB_TASK)
    if not web:
        finding("BUILD-WEB", f"{WEB_TASK} is missing")
    else:
        if not _contains(web.get("tests"), "next build"):
            finding("BUILD-WEB", f"{WEB_TASK} has no `next build` test command")
        if not _contains(web.get("done_criteria"), "next build"):
            finding("BUILD-WEB", f"{WEB_TASK} has no completion criterion requiring `next build`")

    # Real mobile build on the feature rows whose evidence claims an app build.
    for fid in MOBILE_FEATURES:
        feature = features.get(fid)
        if not feature:
            finding("BUILD-MOBILE", f"feature {fid} is missing")
        elif not _contains(feature.get("acceptance_tests"), "flutter build"):
            finding("BUILD-MOBILE", f"feature {fid} acceptance does not require `flutter build`")
    mobile = tasks.get(MOBILE_TASK)
    if not mobile:
        finding("BUILD-MOBILE", f"{MOBILE_TASK} is missing")
    else:
        if not _contains(mobile.get("tests"), "flutter build"):
            finding("BUILD-MOBILE", f"{MOBILE_TASK} has no `flutter build` test command")
        if not _contains(mobile.get("done_criteria"), "flutter build"):
            finding("BUILD-MOBILE", f"{MOBILE_TASK} has no completion criterion requiring `flutter build`")

    # A real rehearsal environment that deploys what the builds produced.
    environment = tasks.get(ENVIRONMENT_TASK)
    rehearsal = tasks.get(REHEARSAL_TASK)
    if not environment:
        finding("DEPLOY-REHEARSAL", f"rehearsal environment task {ENVIRONMENT_TASK} is missing")
    else:
        if "rehearsal" not in environment.get("features", []):
            finding("DEPLOY-REHEARSAL", f"{ENVIRONMENT_TASK} is not registered as a rehearsal task")
        if not _contains(environment.get("tests"), "deploy", "rehearsal"):
            finding("DEPLOY-REHEARSAL", f"{ENVIRONMENT_TASK} has no rehearsal-environment deploy command")
        grants = set(environment.get("allowed_paths", []))
        produces = set(environment.get("produces", []))
        for grant in (REHEARSAL_SCRIPTS, REHEARSAL_INFRA):
            raw = grant.removeprefix("path:")
            if raw not in grants or grant not in produces:
                finding("DEPLOY-REHEARSAL", f"{ENVIRONMENT_TASK} must own {grant} in allowed_paths and produces")
        evidence = f"docs/release-readiness/evidence/{ENVIRONMENT_TASK}/**"
        if evidence not in grants or f"path:{evidence}" not in produces:
            finding("DEPLOY-REHEARSAL", f"{ENVIRONMENT_TASK} must own its evidence path")
        if not _contains(environment.get("done_criteria"), "build", "배포"):
            finding("DEPLOY-REHEARSAL", f"{ENVIRONMENT_TASK} does not require deploying real build artifacts")

    if not rehearsal:
        finding("DEPLOY-REHEARSAL", f"rehearsal task {REHEARSAL_TASK} is missing")
    else:
        if environment and ENVIRONMENT_TASK not in rehearsal.get("prereq_tasks", []):
            finding("DEPLOY-REHEARSAL", f"{REHEARSAL_TASK} does not depend on {ENVIRONMENT_TASK}")
        if REHEARSAL_SCRIPTS not in rehearsal.get("consumes", []):
            finding("DEPLOY-REHEARSAL", f"{REHEARSAL_TASK} does not consume {REHEARSAL_SCRIPTS}")
        if not _contains(rehearsal.get("done_criteria"), "리허설 환경", "배포"):
            finding("DEPLOY-REHEARSAL", f"{REHEARSAL_TASK} does not require a deployed rehearsal environment")

    feature = features.get("rehearsal")
    if not feature:
        finding("DEPLOY-REHEARSAL", "feature rehearsal is missing")
    else:
        owners = set(feature.get("tasks", []))
        if not {ENVIRONMENT_TASK, REHEARSAL_TASK} <= owners:
            finding("DEPLOY-REHEARSAL", f"feature rehearsal must include {ENVIRONMENT_TASK} and {REHEARSAL_TASK}")
        if not _contains(feature.get("acceptance_tests"), "deploy", "rehearsal"):
            finding("DEPLOY-REHEARSAL", "feature rehearsal acceptance does not run the rehearsal deploy")

    return out


def baseline():
    registry = {"tasks": [], "feature_registry": []}
    features = {}
    for fid in WEB_FEATURES:
        features[fid] = {"id": fid, "acceptance_tests": ["cd apps/web && npx next build"]}
    for fid in MOBILE_FEATURES:
        features[fid] = {"id": fid, "acceptance_tests": ["cd apps/mobile && flutter build apk --debug"]}
    features["rehearsal"] = {
        "id": "rehearsal", "tasks": [ENVIRONMENT_TASK, REHEARSAL_TASK],
        "acceptance_tests": ["bash tools/rehearsal/deploy.sh --environment rehearsal"],
    }
    registry["feature_registry"] = list(features.values())
    registry["tasks"] = [
        {"id": WEB_TASK, "tests": ["cd apps/web && npx next build"],
         "done_criteria": ["`npx next build` produces real build artifacts"]},
        {"id": MOBILE_TASK, "tests": ["cd apps/mobile && flutter build apk --debug"],
         "done_criteria": ["`flutter build apk --debug` produces a real app bundle"]},
        {"id": ENVIRONMENT_TASK, "features": ["rehearsal"],
         "prereq_tasks": [],
         "allowed_paths": ["tools/rehearsal/**", "infra/rehearsal/**",
                           f"docs/release-readiness/evidence/{ENVIRONMENT_TASK}/**"],
         "produces": [REHEARSAL_SCRIPTS, REHEARSAL_INFRA,
                      f"path:docs/release-readiness/evidence/{ENVIRONMENT_TASK}/**"],
         "tests": ["bash tools/rehearsal/deploy.sh --environment rehearsal"],
         "done_criteria": ["real build 배포 to the rehearsal environment"]},
        {"id": REHEARSAL_TASK, "features": ["rehearsal"],
         "prereq_tasks": [ENVIRONMENT_TASK], "consumes": [REHEARSAL_SCRIPTS],
         "tests": ["bash tools/rehearsal/verify_rehearsal.sh --environment rehearsal"],
         "done_criteria": ["the 4-week rehearsal runs in the deployed 리허설 환경 with real 빌드 배포"]},
    ]
    return registry


def _tree(registry):
    return {"tasks.json": json.dumps(registry, ensure_ascii=False)}


def selftest():
    base = baseline()
    cases = [("real builds and rehearsal deploy pass", _tree(base), None)]

    def case(name, rule, mutate):
        registry = copy.deepcopy(base)
        mutate(registry)
        cases.append((name, _tree(registry), rule))

    def feature(reg, fid):
        return next(f for f in reg["feature_registry"] if f["id"] == fid)

    def task(reg, tid):
        return next(t for t in reg["tasks"] if t["id"] == tid)

    def drop_web_feature_acceptance(reg):
        feature(reg, "web-coverage")["acceptance_tests"] = ["cargo test -p onjeon-api coverage_status"]

    def drop_web_task_build(reg):
        task(reg, WEB_TASK)["tests"] = ["cd apps/web && npm test"]

    def drop_mobile_acceptance(reg):
        feature(reg, "entry-points")["acceptance_tests"] = ["flutter test"]

    def drop_mobile_task_build(reg):
        task(reg, MOBILE_TASK)["tests"] = ["cd apps/mobile && flutter test"]

    def detach_rehearsal(reg):
        task(reg, REHEARSAL_TASK)["prereq_tasks"] = []

    def synthetic_deploy(reg):
        task(reg, ENVIRONMENT_TASK)["tests"] = ["시험 (운영 기록)"]

    def synthetic_rehearsal_criteria(reg):
        task(reg, REHEARSAL_TASK)["done_criteria"] = ["4주 동안 중요 오류 0건 기록"]

    case("web feature acceptance without next build fails", "BUILD-WEB", drop_web_feature_acceptance)
    case("web task test without next build fails", "BUILD-WEB", drop_web_task_build)
    case("mobile acceptance without flutter build fails", "BUILD-MOBILE", drop_mobile_acceptance)
    case("mobile task test without flutter build fails", "BUILD-MOBILE", drop_mobile_task_build)
    case("rehearsal not depending on the environment task fails", "DEPLOY-REHEARSAL", detach_rehearsal)
    case("synthetic rehearsal record instead of deploy fails", "DEPLOY-REHEARSAL", synthetic_deploy)
    case("rehearsal criteria without a deployed environment fail", "DEPLOY-REHEARSAL", synthetic_rehearsal_criteria)
    return C.run_selftest("check_build_evidence", cases, lambda root: check(
        json.loads((root / "tasks.json").read_text(encoding="utf-8"))))


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=C.ROOT)
    parser.add_argument("--tasks", type=Path)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args(argv[1:])
    if args.selftest:
        return selftest()
    path = args.tasks or args.root / DEFAULT_TASKS
    try:
        registry = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return C.usage_error(f"cannot read tasks {path}: {exc}")
    findings = check(registry, str(path))
    return C.report(findings, "real builds and a rehearsal deploy are required", "build-evidence")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
