#!/usr/bin/env python3
"""Scrub and check host-specific worktree, home, and temp paths in committed logs.

Usage:
  python3 -I tools/scrub_log_paths.py --check FILE [FILE ...]
  python3 -I tools/scrub_log_paths.py --in-place FILE [FILE ...]
  python3 -I tools/scrub_log_paths.py FILE

Exit:
  0: clean (for --check) or scrubbed successfully
  1: leaked host/temp paths detected (for --check)
  2: invalid arguments or I/O error
"""
import argparse
import re
import sys
from pathlib import Path

# Negative lookbehind prevents matching path segments inside URLs or relative paths
# such as https://example.invalid/tmp/file or foo/workspace/bar.
_PREFIX = r"(?<![A-Za-z0-9_.~-])"
_SEG = r"[^/\s'\"`<>)\]]+"

RULES = (
    ("worktree", re.compile(_PREFIX + r"/workspace/" + _SEG + r"/wt/" + _SEG + r"/"), "<worktree>/"),
    ("worktree", re.compile(_PREFIX + r"/workspace/" + _SEG + r"/"), "<worktree>/"),
    ("worktree", re.compile(_PREFIX + r"/workspace/"), "<worktree>/"),
    ("tempdir", re.compile(_PREFIX + r"/var/folders/" + _SEG + r"/" + _SEG + r"/T/" + _SEG + r"/"), "<tempdir>/"),
    ("tempdir", re.compile(_PREFIX + r"/tmp/" + _SEG + r"/"), "<tempdir>/"),
    ("tempdir", re.compile(_PREFIX + r"/tmp/"), "<tempdir>/"),
    ("home", re.compile(_PREFIX + r"/home/" + _SEG + r"/"), "<home>/"),
    ("home", re.compile(_PREFIX + r"/Users/" + _SEG + r"/"), "<home>/"),
)

DETECT = re.compile(
    _PREFIX + r"(?:"
    + r"/workspace/" + _SEG + r"/wt/" + _SEG + r"/"
    + r"|/workspace/" + _SEG + r"/"
    + r"|/workspace/"
    + r"|/var/folders/" + _SEG + r"/" + _SEG + r"/T/" + _SEG + r"/"
    + r"|/tmp/" + _SEG + r"/"
    + r"|/tmp/"
    + r"|/home/" + _SEG + r"/"
    + r"|/Users/" + _SEG + r"/"
    + r")"
)


def scrub_text(text):
    """Replace machine-specific worktree, temp, and home path prefixes deterministically."""
    out = text
    for _, pattern, replacement in RULES:
        out = pattern.sub(replacement, out)
    return out


def find_leaked_paths(text):
    """Return a list of (line_number, matched_prefix) for every leaked path prefix."""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for match in DETECT.finditer(line):
            hits.append((lineno, match.group(0)))
    return hits


def read_utf8(path):
    with Path(path).open("r", encoding="utf-8", newline="") as handle:
        return handle.read()


def write_utf8(path, text):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        handle.write(text)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Scrub or verify host worktree, home, and temporary paths in log files."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 if any file contains leaked paths")
    mode.add_argument("--in-place", action="store_true", help="rewrite each file in place with scrubbed paths")
    parser.add_argument("files", nargs="+", help="log file path(s)")
    args = parser.parse_args(argv)

    if not args.check and not args.in_place and len(args.files) != 1:
        parser.error("stdout mode accepts a single file; pass --in-place or --check for multiple files")

    if args.check:
        total_hits = 0
        for raw_path in args.files:
            try:
                text = read_utf8(raw_path)
            except OSError as exc:
                print(f"scrub_log_paths: {raw_path}: {exc}", file=sys.stderr)
                return 2
            hits = find_leaked_paths(text)
            for lineno, prefix in hits:
                print(f"FAIL {raw_path}:{lineno}: leaked path prefix {prefix}")
            total_hits += len(hits)
        if total_hits:
            print(f"{total_hits} leaked path occurrence(s) found", file=sys.stderr)
            return 1
        print(f"ok   {len(args.files)} file(s) clean")
        return 0

    if args.in_place:
        changed = 0
        for raw_path in args.files:
            try:
                original = read_utf8(raw_path)
                scrubbed = scrub_text(original)
                if scrubbed != original:
                    write_utf8(raw_path, scrubbed)
                    changed += 1
            except OSError as exc:
                print(f"scrub_log_paths: {raw_path}: {exc}", file=sys.stderr)
                return 2
        print(f"ok   scrubbed {changed}/{len(args.files)} file(s)")
        return 0

    try:
        sys.stdout.write(scrub_text(read_utf8(args.files[0])))
    except OSError as exc:
        print(f"scrub_log_paths: {args.files[0]}: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
