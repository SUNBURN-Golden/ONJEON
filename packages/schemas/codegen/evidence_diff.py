"""Compare freshly captured evidence with the published command output."""
import difflib
import re
import sys
from pathlib import Path


TIMINGS = (
    re.compile(r"^(\s+Finished `(?:dev|test)` profile .* target\(s\) in )\d+(?:\.\d+)?s$"),
    re.compile(r"^(test result: .*; finished in )\d+(?:\.\d+)?s$"),
    re.compile(r"^(Ran \d+ tests? in )\d+(?:\.\d+)?s$"),
    re.compile(r"^(✔ .* \()\d+(?:\.\d+)?ms(?=\)$)"),
    re.compile(r"^(ℹ duration_ms )\d+(?:\.\d+)?$"),
)


def comparable_lines(path):
    with path.open(encoding="utf-8", newline="") as log:
        for line in log:
            for timing in TIMINGS:
                line = timing.sub(r"\1<elapsed>", line)
            yield line


def log_diff(published, captured):
    return "".join(difflib.unified_diff(list(comparable_lines(published)), list(comparable_lines(captured)),
                                        fromfile=str(published), tofile=str(captured)))


def main(published, captured):
    diff = log_diff(published, captured)
    sys.stdout.write(diff)
    return int(bool(diff))


if __name__ == "__main__":
    sys.exit(main(*map(Path, sys.argv[1:])))
