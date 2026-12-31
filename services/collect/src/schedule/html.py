"""Read one saved HTML body from stdin. Never request an endpoint."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "tools"))
import html_content_hash  # noqa: E402

print(html_content_hash.RULE, html_content_hash.content_sha256(sys.stdin.buffer.read(), sys.argv[1]))
