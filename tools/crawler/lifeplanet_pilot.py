"""Replay LifePlanet listing fixtures into a local discovery manifest."""

import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .adapters.lifeplanet import (
    ADAPTER_VERSION, DOCUMENT_FIELDS, INSURER_ID, LISTINGS, SOURCE_ID,
    ListingBlocked, ListingChanged, parse_listing,
)
from .product_lists import MAX_LIST_BYTES as PAGE_LIMIT
from .transport import TransportError

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "manifests" / INSURER_ID


def _listing(sale_status):
    return {
        "sale_status": sale_status,
        "request": {"method": "GET", "url": LISTINGS[sale_status]},
        "rows": [],
    }


def _gap(listing, status, reason):
    listing["gap"] = {"acquisition_status": status, "reason": reason}


def _parse_into(listing, body):
    listing["response_sha256"] = hashlib.sha256(body).hexdigest()
    try:
        rows = parse_listing(body, listing["sale_status"])
    except ListingBlocked as error:
        _gap(listing, "blocked", str(error))
    except ListingChanged as error:
        _gap(listing, "failed", str(error))
    else:
        listing["rows"] = rows
        listing["termination"] = {"basis": "embedded_outData.prdList", "page_count": 1, "row_count": len(rows)}


def _manifest(listings):
    return {
        "schema_version": "1.0.0",
        "adapter_version": ADAPTER_VERSION,
        "source_id": SOURCE_ID,
        "insurer_id": INSURER_ID,
        "channel": "insurer_disclosure",
        "fixture_only": True,
        "queried_doc_roles": list(DOCUMENT_FIELDS),
        "complete": all("termination" in listing for listing in listings),
        "listings": listings,
    }


def replay(captures):
    listings = []
    for status in LISTINGS:
        listing = _listing(status)
        listings.append(listing)
        try:
            with captures[status].open("rb") as capture:
                body = capture.read(PAGE_LIMIT + 1)
        except FileNotFoundError:
            _gap(listing, "unqueried", "capture_unavailable")
            continue
        except OSError:
            _gap(listing, "failed", "capture_unreadable")
            continue
        if len(body) > PAGE_LIMIT:
            _gap(listing, "failed", "listing_size_limit")
            continue
        _parse_into(listing, body)
    return _manifest(listings)


def replay_responses(responses):
    """Consume simulated crawler outcomes in tab order, stopping on a host block."""
    responses = iter(responses)
    listings = []
    stop = False
    for status in LISTINGS:
        listing = _listing(status)
        listings.append(listing)
        if stop:
            _gap(listing, "unqueried", "previous_listing_fetch_stopped")
            continue
        outcome = next(responses, None)
        if outcome is None:
            _gap(listing, "unqueried", "capture_unavailable")
            continue
        listing["observed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if outcome.status is not None:
            listing["http_status"] = outcome.status
        try:
            if outcome.url != LISTINGS[status]:
                _gap(listing, "failed", "unexpected_listing_url")
                stop = True
            elif outcome.kind != "success":
                blocked = outcome.kind in {"blocked", "redirect", "rate_limited", "deferred_cap"}
                _gap(listing, "blocked" if blocked else "failed", outcome.reason)
                stop = True
            elif outcome.status != 200:
                _gap(listing, "failed", "unexpected_http_status")
                stop = True
            else:
                body = bytearray()
                for chunk in outcome.body_iter:
                    if len(body) + len(chunk) > PAGE_LIMIT:
                        _gap(listing, "failed", "listing_size_limit")
                        stop = True
                        break
                    body.extend(chunk)
                if stop:
                    continue
                headers = outcome.headers or {}
                length = headers.get("content-length")
                if ("transfer-encoding" not in headers and length is not None
                        and (length.strip().lstrip("0") or "0") != str(len(body))):
                    _gap(listing, "failed", "listing_length_mismatch")
                    stop = True
                    continue
                _parse_into(listing, body)
                stop = listing.get("gap", {}).get("acquisition_status") == "blocked"
        except (TransportError, OSError):
            _gap(listing, "failed", "listing_body_unreadable")
            stop = True
        finally:
            outcome.close()
    return _manifest(listings)


def write_manifest(manifest, output):
    """Publish the whole run atomically. A replay of identical inputs uses the same file."""
    body = (json.dumps(manifest, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
    destination = output / f"{hashlib.sha256(body).hexdigest()}.json"
    output.mkdir(parents=True, exist_ok=True)
    temp_path = None
    try:
        with NamedTemporaryFile(dir=output, prefix=".manifest-", delete=False) as file:
            temp_path = Path(file.name)
            file.write(body)
            file.flush()
            os.fsync(file.fileno())
        try:
            os.link(temp_path, destination)
        except FileExistsError:
            if destination.read_bytes() != body:
                raise ValueError("existing manifest conflicts with its content hash") from None
    finally:
        if temp_path is not None:
            temp_path.unlink(missing_ok=True)
    return destination


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    local = commands.add_parser("replay", help="replay two local captures as test evidence")
    local.add_argument("--on-sale", type=Path, required=True)
    local.add_argument("--discontinued", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        manifest = replay({"on_sale": args.on_sale, "discontinued": args.discontinued})
        destination = write_manifest(manifest, OUTPUT)
    except (OSError, ValueError) as error:
        print(f"pilot failed: {error}", file=sys.stderr)
        return 2

    rows = [row for listing in manifest["listings"] for row in listing["rows"]]
    documents = [document for row in rows for document in row["expected_documents"]]
    listed = sum("document_request" in document for document in documents)
    print(f"{destination.relative_to(ROOT)}")
    print(f"fixture_only={manifest['fixture_only']} complete={manifest['complete']} "
          f"rows={len(rows)} expected_documents={len(documents)} listed_documents={listed}")
    return 0 if manifest["complete"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
