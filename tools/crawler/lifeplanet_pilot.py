"""Run the LifePlanet listing pilot and publish one local discovery manifest."""

import argparse
import hashlib
import json
import os
import sys
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

from .adapters.lifeplanet import (
    ADAPTER_VERSION, DOCUMENT_FIELDS, INSURER_ID, LISTINGS, SOURCE_ID,
    ListingBlocked, ListingChanged, parse_listing,
)
from .config import ConfigError, load_config
from .hostlimit import HostRateLimiter
from .polite import PoliteFetcher
from .robots import RobotsCache
from .transport import ENV_ALLOW_NETWORK, TransportError, UrllibTransport

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "data" / "manifests" / INSURER_ID
PAGE_LIMIT = 8 * 1024 * 1024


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


def _manifest(listings, *, fixture_only):
    return {
        "schema_version": "1.0.0",
        "adapter_version": ADAPTER_VERSION,
        "source_id": SOURCE_ID,
        "insurer_id": INSURER_ID,
        "channel": "insurer_disclosure",
        "fixture_only": fixture_only,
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
    return _manifest(listings, fixture_only=True)


def enumerate_live(fetcher, page_limit, *, fixture_only=True):
    """Enumerate the listings through a fetcher. The live CLI explicitly marks observations."""
    listings = []
    stop = False
    for status, url in LISTINGS.items():
        listing = _listing(status)
        listings.append(listing)
        if stop:
            _gap(listing, "unqueried", "previous_listing_fetch_stopped")
            continue
        outcome = fetcher.fetch(url, SOURCE_ID, headers={"Accept": "text/html"}, max_bytes=page_limit)
        listing["observed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        if outcome.status is not None:
            listing["http_status"] = outcome.status
        try:
            if outcome.kind != "success":
                blocked = outcome.kind in {"blocked", "redirect", "rate_limited", "deferred_cap"}
                _gap(listing, "blocked" if blocked else "failed", outcome.reason)
                stop = True
            elif outcome.status != 200:
                _gap(listing, "failed", "unexpected_http_status")
                stop = True
            else:
                _parse_into(listing, b"".join(outcome.body_iter))
                stop = listing.get("gap", {}).get("acquisition_status") == "blocked"
        except (TransportError, OSError):
            _gap(listing, "failed", "listing_body_unreadable")
            stop = True
        finally:
            outcome.close()
    return _manifest(listings, fixture_only=fixture_only)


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
    live = commands.add_parser("live", help="manual T-DT-04 execution in the approved O19 environment")
    live.add_argument("--crawler-config", type=Path, required=True)
    live.add_argument("--o19-approved", action="store_true", help="confirm the designated O19 environment is approved")
    args = parser.parse_args(argv)

    try:
        if args.command == "replay":
            manifest = replay({"on_sale": args.on_sale, "discontinued": args.discontinued})
        else:
            if not args.o19_approved:
                parser.error("live enumeration needs the approved O19 environment")
            config = load_config(args.crawler_config)
            if not config.network_enabled or os.environ.get(ENV_ALLOW_NETWORK) != "1":
                parser.error(f"live enumeration needs network_enabled and {ENV_ALLOW_NETWORK}=1")
            config = replace(config, max_attempts=1, daily_request_cap_default=min(3, config.daily_request_cap_default))
            transport = UrllibTransport(config)
            fetcher = PoliteFetcher(transport, RobotsCache.from_config(transport, config), HostRateLimiter(config), config)
            manifest = enumerate_live(fetcher, min(PAGE_LIMIT, config.object_cap_bytes), fixture_only=False)
        destination = write_manifest(manifest, OUTPUT)
    except (ConfigError, OSError, ValueError) as error:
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
