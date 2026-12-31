"""Reject unqualified market-wide claims in static public UI strings (I17)."""
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
CLAIM = re.compile(r"전\s*수(?:\s*(?:조사|확보|제공|수집))?|모든\s*(?:보험\s*)?상품|전체\s*시장|100\s*%\s*확보")


def violations(root):
    for folder in ["apps/mobile/lib", "apps/web/app/(public)", "apps/web/lib", "services/api/src/public"]:
        for file in (root / folder).rglob("*"):
            if file.suffix not in (".rs", ".dart", ".ts", ".tsx", ".js", ".html"):
                continue
            for line_no, line in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
                if CLAIM.search(line):
                    yield f"{file.relative_to(root)}:{line_no}: static completeness claim lacks independent denominator"


if __name__ == "__main__":
    found = list(violations(ROOT))
    if found:
        print("\n".join(found), file=sys.stderr)
        sys.exit(1)
    print("I17 PASS public copy contains no static market-wide claims")
