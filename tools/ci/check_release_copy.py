#!/usr/bin/env python3
"""I15 source lint for release copy in web, mobile and display API code/resources."""
import argparse
import html
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ci_common as C


SURFACES = ("apps/web", "apps/mobile", "services/api/src", "services/scenario-api/src")
COPY_FILES = {
    ".arb", ".css", ".csv", ".dart", ".ftl", ".html", ".js", ".json", ".jsx", ".kt",
    ".md", ".mdx", ".mjs", ".po", ".properties", ".rs", ".strings", ".svg", ".swift",
    ".toml", ".ts", ".tsx", ".txt", ".xml", ".yaml", ".yml",
}
IGNORE = ("**/test/**", "**/tests/**", "**/__tests__/**", "**/integration_test/**",
          "evidence/**", "**/build/**", "**/.next/**", "**/target/**", "**/tool/**",
          "**/*_test.*", "**/*.test.*", "**/*.spec.*", "**/README.md")
PATTERNS = {phrase: re.compile(r"\s*".join(phrase.replace(" ", "")))
            for phrase in ("전문가 검수", "검수 완료")}
UNICODE_ESCAPE = re.compile(r"\\u(?:\{([0-9a-fA-F]{1,6})\}|([0-9a-fA-F]{4}))")
WHITESPACE_ESCAPE = re.compile(r"\\[nrt]")


def decode_escape(match):
    value = int(match[1] or match[2], 16)
    return chr(value) if value <= 0x10FFFF else match[0]


def check(root):
    findings = []
    for surface in SURFACES:
        for rel, path in C.iter_files(root / surface, IGNORE, COPY_FILES):
            display_path = f"{surface}/{rel}"
            raw = path.read_text(encoding="utf-8")
            text = UNICODE_ESCAPE.sub(decode_escape, html.unescape(raw))
            text = WHITESPACE_ESCAPE.sub(" ", text)
            text = unicodedata.normalize("NFKC", text)
            text = "".join(char for char in text if unicodedata.category(char) != "Cf")
            for phrase, pattern in PATTERNS.items():
                match = pattern.search(text)
                if match:
                    findings.append(C.Finding("COPY-I15", display_path, 0, f"release copy contains '{phrase}'"))
    return findings


def selftest():
    return C.run_selftest("check_release_copy", [
        ("web route outside public group", {"apps/web/app/help/page.tsx": "전문가 검수"}, "COPY-I15"),
        ("web localization", {"apps/web/locales/ko.json": '{"label":"검수&nbsp;완료"}'}, "COPY-I15"),
        ("mobile accessibility text", {"apps/mobile/lib/a.dart": 'Semantics(label: "전문가검수");'}, "COPY-I15"),
        ("mobile localization", {"apps/mobile/l10n/ko.arb": '{"label":"검수\\u0020완료"}'}, "COPY-I15"),
        ("mobile escaped line break", {"apps/mobile/lib/a.dart": 'Text("전문가\\n검수");'}, "COPY-I15"),
        ("API presentation template", {"services/api/src/display/notice.rs": "검수\n완료"}, "COPY-I15"),
        ("allowed explanation", {"apps/mobile/lib/a.dart": "공시 자료와 출처 확인"}, None),
        ("test fixture", {"apps/web/app/help/page.test.tsx": "전문가 검수"}, None),
        ("mobile evidence artifacts", {"apps/mobile/evidence/PR_NOTES.md": "전문가 검수"}, None),
        ("mobile feature evidence copy", {"apps/mobile/lib/features/evidence/screen.dart": "전문가 검수"}, "COPY-I15"),
        ("API public evidence copy", {"services/api/src/public/evidence/copy.rs": "검수 완료"}, "COPY-I15"),
    ], check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=C.ROOT)
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    try:
        if args.selftest:
            return selftest()
        if not args.root.is_dir():
            return C.usage_error(f"not a directory: {args.root}")
        return C.report(check(args.root), "release copy lint passed", "check_release_copy")
    except (OSError, UnicodeError) as exc:
        return C.usage_error(str(exc))


if __name__ == "__main__":
    sys.exit(main())
