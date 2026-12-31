"""Opt-in page restoration. Every extracted amount is held for review."""
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import re
import subprocess

import docproc as base

DPI = 216
STRATEGIES = {"auto", "text", "scan"}
ORDERS = {"single", "two_columns", "hwp"}


def require(condition):
    if not condition:
        raise ValueError("Invalid or ambiguous page layout")


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def ocr_lines(tsv):
    """Convert Tesseract word boxes to top-left PDF points, keeping uncertainty."""
    groups = {}
    for row in csv.DictReader(io.StringIO(tsv), delimiter="\t", quoting=csv.QUOTE_NONE):
        if row["level"] != "5" or not row["text"].strip():
            continue
        require(row["page_num"] == "1")
        x, y, width, height = (int(row[k]) for k in ("left", "top", "width", "height"))
        require(x >= 0 and y >= 0 and width > 0 and height > 0)
        box = [v * 72 / DPI for v in (x, y, x + width, y + height)]
        key = tuple(row[k] for k in ("block_num", "par_num", "line_num"))
        groups.setdefault(key, []).append({"text": row["text"], "bbox": box})
    result = []
    for words in groups.values():
        bounds = zip(*(word["bbox"] for word in words))
        box = [fn(values) for fn, values in zip((min, min, max, max), bounds)]
        result.append({"words": words, "bbox": box, "quote": " ".join(w["text"] for w in words),
                       "quote_basis": "ocr-transcription"})
    require(result)
    return result


def scan(pdf, page):
    version = subprocess.run(["tesseract", "--version"], capture_output=True, timeout=10)
    match = re.match(rb"tesseract ([0-9]+\.[0-9]+\.[0-9]+)", version.stdout)
    require(not version.returncode and match)
    raster = subprocess.run(
        ["pdftoppm", "-gray", "-singlefile", "-r", str(DPI), "-f", str(page), "-l", str(page), str(pdf)],
        capture_output=True, timeout=60)
    require(not raster.returncode and raster.stdout.startswith(b"P5"))
    result = subprocess.run(["tesseract", "stdin", "stdout", "-l", "kor+eng", "--dpi", str(DPI), "tsv"],
                            input=raster.stdout, capture_output=True, timeout=60)
    require(not result.returncode and b"Failed loading language" not in result.stderr)
    return ocr_lines(result.stdout.decode("utf-8")), match[1].decode("ascii")


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def grid(table):
    """Explicit PDF-point cuts. Each covered slot belongs to exactly one merged cell."""
    xs, ys = table["x"], table["y"]
    for cuts in (xs, ys):
        require(isinstance(cuts, list) and len(cuts) > 1 and all(map(number, cuts))
                and all(a < b for a, b in zip(cuts, cuts[1:])))
    require(len(xs) * len(ys) <= 10000)
    occupied, cells = set(), []
    for row, col, height, width in table.get("spans", []):
        require(all(type(x) is int and x > 0 for x in (row, col, height, width))
                and row + height <= len(ys) and col + width <= len(xs))
        slots = {(i, j) for i in range(row, row + height) for j in range(col, col + width)}
        require(not slots & occupied)
        occupied.update(slots)
        cells.append((row, col, height, width))
    cells.extend((r, c, 1, 1) for r in range(1, len(ys)) for c in range(1, len(xs))
                 if (r, c) not in occupied)
    return [dict(row=r, column=c, row_span=h, column_span=w,
                 bbox=[xs[c-1], ys[r-1], xs[c+w-1], ys[r+h-1]])
            for r, c, h, w in sorted(cells)]


def contains(box, inner):
    return box[0] <= inner[0] and box[1] <= inner[1] and box[2] >= inner[2] and box[3] >= inner[3]


def restore(lines, options):
    """Return source occurrences and separate reading-order hints without editing quotes."""
    order = options.get("order", "single")
    require(order in ORDERS and lines)
    cells = grid(options["table"]) if "table" in options else []
    ordered = []
    for index, source in enumerate(lines):
        line = dict(source)
        box = line["bbox"]
        require(len(box) == 4 and all(map(number, box)) and box[0] < box[2] and box[1] < box[3])
        column = 0
        if order == "two_columns":
            split = options["gutter_x"]
            require(number(split) and split > 0)
            # A spanning line cannot be assigned to either column safely.
            require(box[2] <= split or box[0] >= split)
            column = int(box[0] >= split)
        matches = [cell for cell in cells if contains(cell["bbox"], box)]
        line["table_cell"] = matches[0] if len(matches) == 1 else None
        hint = {"source_line": index + 1}
        if order == "hwp":
            # HWP-converted text sometimes emits positioned words in stream order.
            hint["reading_order"] = sorted(range(len(line["words"])),
                                           key=lambda i: line["words"][i]["bbox"][0])
        if re.search(r"[\ue000-\uf8ff\ufffd]", line["quote"]):
            hint["unresolved_glyph"] = True
        if cells and not matches:
            hint["unresolved_cell"] = True
        if re.fullmatch(r"<개정\s+[^<>]+>", line["quote"]):
            hint["revision_note"] = True
        ordered.append(((column, box[1], box[0], index), line, hint))
    return [(line, hint) for _, line, hint in sorted(ordered)]


def extract(pdf, plan, origin):
    pdf = Path(pdf).resolve(strict=True)
    require(pdf.stat().st_size <= 256 * 1024 * 1024 and origin in ("pipeline", "fixture"))
    with pdf.open("rb") as stream:
        require(stream.read(5) == b"%PDF-")
        stream.seek(0)
        sha = hashlib.file_digest(stream, "sha256").hexdigest()
    version = base.tool_version()
    require(version.startswith("24.02."))
    result = assemble(plan, sha, version, origin, lambda n, strategy: read_page(pdf, n, strategy, version))
    # The input mount is read-only. On host also reject any source changed during extraction.
    with pdf.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == sha)
    return result


def read_page(pdf, page, strategy, version):
    lines = [] if strategy == "scan" else base.page_lines(pdf, page)
    if not lines:
        require(strategy != "text")
        lines, ocr_version = scan(pdf, page)
        return lines, "tesseract-kor-eng", ocr_version, None
    layout = base.run(["-layout", "-f", str(page), "-l", str(page), str(pdf), "-"]).decode()
    return lines, "poppler-pdftotext-bbox-layout", version, layout


def assemble(plan, sha, version, origin, read):
    specs = base.validate_specs(plan["segments"])
    configs = plan["pages"]
    expected = {str(page) for s in specs for page in range(s["page_from"], s["page_to"] + 1)}
    require(isinstance(configs, dict) and set(configs) == expected)
    segments, clauses, pages, candidates = [], [], [], []
    for spec, original in zip(specs, plan["segments"]):
        start, end, role, rule = (spec[k] for k in ("page_from", "page_to", "doc_role", "seg_rule_ver"))
        sid = base.segment_id(sha, start, end, role, rule)
        segment = {**spec, "id": sid, "raw_asset_id": f"raw:sha256:{sha}", "origin": origin}
        segment_clauses, layout_text = [], []
        uncertain = False
        for page in range(start, end + 1):
            options = configs[str(page)]
            strategy = options["strategy"]
            require(strategy in STRATEGIES)
            require(options.get("printed_page") is None or isinstance(options["printed_page"], str))
            lines, tool, tool_version, text = read(page, strategy)
            if text is not None:
                layout_text.append(text)
            uncertain |= tool == "tesseract-kor-eng"
            settings = digest(json.dumps([options, version, tool, tool_version], sort_keys=True))[:12]
            edition = f"docproc-layout@2.0.{settings}"
            record = {"page": page, "strategy": "scan" if tool == "tesseract-kor-eng" else "text",
                      "extractor": {"tool": tool, "version": tool_version},
                      "poppler_version": version, "extraction_edition": edition, "lines": []}
            for n, (line, hint) in enumerate(restore(lines, options), 1):
                heading = base.printed_path(line["quote"])
                slug = f"{heading[1]}-line-{n}" if heading else f"line-{n}"
                cid = base.clause_id(sid, slug, page, edition)
                uncertain |= bool(hint.get("unresolved_glyph") or hint.get("unresolved_cell"))
                record["lines"].append({"clause_id": cid, **hint})
                segment_clauses.append({
                    **line, "id": cid, "segment_id": sid, "raw_asset_id": segment["raw_asset_id"],
                    "page": page, "printed_page": options.get("printed_page"),
                    "coordinate_system": "pdf-points-top-left-xmin-ymin-xmax-ymax",
                    "clause_path": heading[0] if heading else slug, "path_slug": slug,
                    "clause_path_basis": "printed" if heading else "inferred",
                    "extraction_edition": edition, "extractor": record["extractor"],
                    "origin": origin, "review_status": "hold", "hold_reason": "extraction_uncertain",
                })
            pages.append(record)
        if len(layout_text) == end - start + 1:
            segment["fingerprint"] = base.fingerprint(layout_text, version)
        confirmed = (not uncertain and spec["boundary"] == "confirmed"
                     and original.get("first_quote_sha256") == digest(segment_clauses[0]["quote"])
                     and original.get("last_quote_sha256") == digest(segment_clauses[-1]["quote"]))
        segment["boundary"] = "confirmed" if confirmed else "unconfirmed"
        candidate = {"segment_id": sid, "review_status": "hold", "hold_reason": "extraction_uncertain"}
        if confirmed and role in ("terms", "rider_terms", "annex"):
            candidate = {"segment_id": sid, "review_status": "pending"}
        candidates.append(candidate)
        clauses.extend(segment_clauses)
        segments.append(segment)
    return {"schema_version": "docproc-2.0", "origin": origin, "raw_sha256": sha, "plan": plan,
            "segments": segments, "pages": pages, "clauses": clauses, "realizes_candidates": candidates}


def verify(pdf, output):
    expected = extract(pdf, output["plan"], output["origin"])
    require(json.dumps(output, sort_keys=True) == json.dumps(expected, sort_keys=True))
    for line in output["clauses"]:
        if line["quote_basis"] == "poppler-layout-region":
            require(base.check_region(pdf, line["page"], line) == line["quote"])
    return True
