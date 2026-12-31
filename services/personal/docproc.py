"""Isolated stdin-only reader for one-page synthetic policy statements."""
import json
import resource
import subprocess
import sys
from xml.etree import ElementTree


def extract():
    resource.setrlimit(resource.RLIMIT_CPU, (5, 5))
    resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
    data = sys.stdin.buffer.read((4 << 20) + 1)
    if not data.startswith(b"%PDF-") or len(data) > (4 << 20):
        raise ValueError()
    result = subprocess.run(["pdftotext", "-bbox", "-", "-"], input=data,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            timeout=7, check=True)
    pages = ElementTree.fromstring(result.stdout).findall(".//{*}page")
    if len(pages) != 1:
        raise ValueError()
    fields = []
    for word in pages[0].iterfind(".//{*}word"):
        field, sep, value = (word.text or "").partition("=")
        if not sep or field not in {"product", "code", "date", "insured_amount_krw"}:
            raise ValueError()
        box = dict(page=1, x0=float(word.get("xMin")), y0=float(word.get("yMin")),
                   x1=float(word.get("xMax")), y1=float(word.get("yMax")))
        fields.append(dict(field=field, read_value=value, source_region=box))
    if len(fields) != 4:
        raise ValueError()
    return fields


if __name__ == "__main__":
    try:
        print(json.dumps(extract()))
    except (OSError, ValueError, TypeError, ElementTree.ParseError, subprocess.SubprocessError):
        sys.exit(1)
