#!/usr/bin/env python3
"""Check every source URL in the dataset. Standard library only.

Link rot is how a verified directory quietly becomes wrong, so this runs weekly
and on pull requests that touch company data.

The important design decision: a 403 or 429 from a company site is **not** a
broken link. Several perfectly healthy vendors (and the registry's own
documentation pages) refuse automated requests. Those are reported as
"blocked" and do not fail the build, because turning a bot filter into a red
build trains people to ignore the check. The same goes for a site that does not
answer, because some firewalls drop traffic from CI servers: that is a warning.
Only 404/410, and hosts that are gone or refuse the connection on two attempts,
count as broken.

Usage:
    python3 scripts/linkcheck.py
    python3 scripts/linkcheck.py --json report.json
"""

from __future__ import annotations

import argparse
import errno
import json
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from config import REPO

ROOT = Path(__file__).resolve().parent.parent
COMPANY_DIR = ROOT / "data" / "companies"

USER_AGENT = f"Mozilla/5.0 (compatible; linkcheck/1.0; +https://github.com/{REPO})"
TIMEOUT = 25
RETRY_AFTER = 20  # seconds before a failed connection gets its second attempt

# Hosts that reliably answer bots are still worth marking, so a maintainer can
# check them by hand rather than wondering whether the check is lying.
BLOCKED_CODES = {401, 403, 405, 406, 429, 503}


def probe(url: str) -> tuple[str, str, str]:
    """Return (url, status, detail) where status is ok|blocked|broken|warning."""
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "*/*"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return url, "ok", f"HTTP {response.status}"
    except urllib.error.HTTPError as exc:
        if exc.code in BLOCKED_CODES:
            return url, "blocked", f"HTTP {exc.code} (bots refused; verify by hand)"
        if exc.code in {404, 410}:
            return url, "broken", f"HTTP {exc.code}"
        return url, "warning", f"HTTP {exc.code}"
    except urllib.error.URLError as exc:
        # No answer, or no route from this machine, says nothing about the site.
        if isinstance(exc.reason, TimeoutError) or getattr(exc.reason, "errno", None) == errno.ENETUNREACH:
            return url, "warning", f"no answer: {exc.reason}"
        return url, "broken", f"connection failed: {exc.reason}"
    except TimeoutError:
        return url, "warning", "timed out"
    except Exception as exc:  # noqa: BLE001
        return url, "warning", f"{type(exc).__name__}: {exc}"


def probe_all(urls: list[str]) -> list[tuple[str, str, str]]:
    """Probe every URL, and the unreachable ones once more, one at a time."""
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(probe, urls))
    if any(detail.startswith("connection failed") for _, _, detail in results):
        time.sleep(RETRY_AFTER)
    return [probe(url) if detail.startswith("connection failed") else (url, status, detail)
            for url, status, detail in results]


def collect() -> dict[str, set[str]]:
    """Every unique source URL with the companies that rely on it."""
    seen: dict[str, set[str]] = {}
    for path in sorted(COMPANY_DIR.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        urls = [s["url"] for s in record["sources"]]
        urls += [record.get(field) for field in ("website", "employees_source", "delivery_source")]
        for url in filter(None, urls):
            seen.setdefault(url, set()).add(record["id"])
    return dict(sorted(seen.items()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", help="also write a JSON report to this path")
    args = parser.parse_args()

    urls = collect()
    if not urls:
        sys.exit("no source URLs found")

    buckets: dict[str, list[tuple[str, str, set[str]]]] = {"broken": [], "blocked": [], "warning": [], "ok": []}
    for url, status, detail in probe_all(list(urls)):
        buckets[status].append((url, detail, urls[url]))

    for status in ("broken", "blocked", "warning"):
        for url, detail, owners in buckets[status]:
            print(f"{status.upper():8} {url}: {detail} (used by: {', '.join(sorted(owners))})")

    print(f"\nchecked {len(urls)} unique source URLs: "
          f"{len(buckets['ok'])} ok, {len(buckets['blocked'])} blocked by bot filters, "
          f"{len(buckets['warning'])} warnings, {len(buckets['broken'])} broken")

    if buckets["broken"]:
        print("Broken links need fixing. Replace the source or restore the claim.")

    if args.json:
        Path(args.json).write_text(
            json.dumps(
                {status: [{"url": u, "detail": d, "companies": sorted(o)} for u, d, o in items]
                 for status, items in buckets.items()},
                indent=2,
                ensure_ascii=False,
            ) + "\n",
            encoding="utf-8",
        )

    return 1 if buckets["broken"] else 0


if __name__ == "__main__":
    sys.exit(main())
