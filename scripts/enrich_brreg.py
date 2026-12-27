#!/usr/bin/env python3
"""Enrich company records from the Norwegian Central Coordinating Register for
Legal Entities (Enhetsregisteret), via the free, open Brønnøysund Register
Centre API. No API key, no dependencies.

Two modes:

  propose   Search the registry for an entity that matches a company name and
            print ranked candidates. This is ASSISTIVE ONLY. The registry's
            name search is fuzzy: searching for "NorSIS" returns a carpentry
            sole proprietorship. A human must confirm the organisasjonsnummer
            once. After that, `refresh` is safe and automatic.

  refresh   For entries that already carry a confirmed `org_nr`, re-read the
            registry and report (or apply) the derived fields: employee count,
            municipalities with a registered workplace, homepage, founding date,
            rename history.

Usage:
    python3 scripts/enrich_brreg.py propose --all
    python3 scripts/enrich_brreg.py propose --id river-security
    python3 scripts/enrich_brreg.py refresh --all
    python3 scripts/enrich_brreg.py refresh --all --write
    python3 scripts/enrich_brreg.py refresh --all --write --only-changed    # the scheduled check

In the penetration testing directory, `refresh --all` covers only the companies
that are not in the full directory. The rest are refreshed there and copied.

Registry field notes:
  * `antallAnsatte` is the headcount the company reported to the registry. It
    covers the whole legal entity, not just security staff, and it can be
    stale, which is why we always store `brreg_employees_as_of`.
  * `underenheter` are the registered workplaces of an entity. They show where
    the company is in Norway, not where its security team sits.
  * `historiskeNavn` is the authoritative rename history. This is what lets us
    state "formerly Watchcom" as a verified fact instead of folklore.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from config import PENTEST_VIEW, REPO

ROOT = Path(__file__).resolve().parent.parent
COMPANY_DIR = ROOT / "data" / "companies"
CACHE_DIR = ROOT / ".build-tmp" / "brreg-cache"
PROPOSAL_PATH = ROOT / ".build-tmp" / "brreg-proposals.json"

API = "https://data.brreg.no/enhetsregisteret/api/enheter"
BRANCH_API = "https://data.brreg.no/enhetsregisteret/api/underenheter"

# Legal forms and filler words that carry no identifying weight when matching a
# company name from the list against a registry entry.
LEGAL_TOKENS = {
    "AS", "ASA", "ANS", "DA", "ENK", "NUF", "SA", "STI", "BA", "IKS", "KF",
    "FKF", "AVD", "FILIAL", "NORGE", "NORWAY", "NORSK", "NORSKE", "NORWEGIAN",
}


def _norm(value: str) -> str:
    """Normalise a company name for comparison."""
    value = value.upper()
    for char, repl in (("&", " OG "), ("Æ", "AE"), ("Ø", "O"), ("Å", "A")):
        value = value.replace(char, repl)
    return " ".join("".join(c if c.isalnum() or c == "-" else " " for c in value).split())


def _tokens(value: str) -> list[str]:
    return [t for t in _norm(value).replace("-", " ").split() if t not in LEGAL_TOKENS]


def _fetch(url: str) -> str:
    request = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"{REPO.split('/')[1]}/1.0 (+https://github.com/{REPO})",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        body = response.read().decode("utf-8")
    time.sleep(0.34)  # be polite to a public API we depend on
    return body


def search(name: str) -> list[dict]:
    """Name search, cached on disk. `refresh` never uses the cache: a cached
    answer would record a check that never happened."""
    cached = CACHE_DIR / f"search-{_norm(name).replace(' ', '_')}.json"
    if not cached.exists():
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        query = urllib.parse.urlencode({"navn": name, "size": 25})
        cached.write_text(_fetch(f"{API}?{query}"), encoding="utf-8")
    return json.loads(cached.read_text(encoding="utf-8")).get("_embedded", {}).get("enheter", [])


def workplaces(org_nr: str) -> list[str]:
    """Municipalities with an active registered workplace."""
    query = urllib.parse.urlencode({"overordnetEnhet": org_nr, "size": 1000})
    branches = json.loads(_fetch(f"{BRANCH_API}?{query}")).get("_embedded", {}).get("underenheter", [])
    addresses = [b.get("beliggenhetsadresse") or {} for b in branches if not b.get("nedleggelsesdato")]
    return [a["kommune"] for a in addresses if a.get("landkode") == "NO" and a.get("kommune")]


def score(target: str, candidate: dict) -> float:
    """Heuristic 0..1 confidence that a registry entry is the company we mean."""
    want = set(_tokens(target))
    got = set(_tokens(candidate.get("navn", "")))
    if not want or not got:
        return 0.0

    overlap = len(want & got) / len(want)
    # Extra tokens the candidate carries that we did not ask for mean it is
    # probably a different, unrelated business ("...GINTAUTAS NORSIS").
    extra = len(got - want)
    value = overlap - (0.18 * extra)
    if got == want:
        value += 0.35
    if candidate.get("organisasjonsform", {}).get("kode") in {"AS", "ASA", "NUF"}:
        value += 0.12
    if candidate.get("registrertIForetaksregisteret"):
        value += 0.08
    if candidate.get("harRegistrertAntallAnsatte"):
        value += 0.08
    if candidate.get("konkurs") or candidate.get("underAvvikling"):
        value -= 0.5
    return max(0.0, min(1.0, value))


def registry_alerts(candidate: dict) -> list[str]:
    """Statuses that mean the entity may no longer be able to sell anything."""
    alerts = []
    if candidate.get("slettedato"):
        alerts.append(f"DELETED from the registry on {candidate['slettedato']}")
    if candidate.get("konkurs"):
        alerts.append("BANKRUPT")
    if candidate.get("underAvvikling") or candidate.get("underTvangsavviklingEllerTvangsopplosning"):
        alerts.append("WINDING UP")
    return alerts


def describe(candidate: dict) -> str:
    org_form = candidate.get("organisasjonsform", {}).get("kode", "?")
    address = candidate.get("forretningsadresse") or {}
    city = address.get("poststed") or address.get("kommune") or "-"
    country = address.get("landkode") or "-"
    employees = candidate.get("antallAnsatte")
    names = [h.get("navn") for h in candidate.get("historiskeNavn") or []]
    alerts = registry_alerts(candidate)
    return (
        f"{candidate.get('organisasjonsnummer')}  {candidate.get('navn')} "
        f"[{org_form}] emp={employees if employees is not None else '-'} "
        f"{city}/{country} founded={candidate.get('stiftelsesdato') or '-'}"
        f"{' former=' + ' <- '.join(names) if names else ''}"
        f"{' ' + ', '.join(alerts) if alerts else ''}"
    )


def load_companies(only_id: str | None = None) -> list[tuple[Path, dict]]:
    out = []
    for path in sorted(COMPANY_DIR.glob("*.json")):
        record = json.loads(path.read_text(encoding="utf-8"))
        if only_id and record.get("id") != only_id:
            continue
        out.append((path, record))
    if only_id and not out:
        sys.exit(f"No company with id {only_id!r}.")
    return out


def cmd_propose(args: argparse.Namespace) -> int:
    proposals = {}
    for _, record in load_companies(args.id):
        target = record["name"]
        queries = [target]
        words = [t for t in _tokens(target) if len(t) > 3]
        if words and words[0] != _norm(target):
            queries.append(words[0])

        scored = []
        seen = set()
        for query in queries:
            for candidate in search(query):
                org_nr = candidate.get("organisasjonsnummer")
                if not org_nr or org_nr in seen:
                    continue
                seen.add(org_nr)
                scored.append((score(target, candidate), candidate))
        scored.sort(key=lambda pair: (-pair[0], -(pair[1].get("antallAnsatte") or 0)))

        print(f"\n=== {record['id']}  (search: {target})  [{record.get('category')}]")
        if not scored:
            print("    no registry match, likely no Norwegian entity (foreign vendor)")
        for value, candidate in scored[:3]:
            print(f"    {value:0.2f}  {describe(candidate)}")
        proposals[record["id"]] = [
            {"score": round(value, 3), **candidate} for value, candidate in scored[:5]
        ]

    PROPOSAL_PATH.parent.mkdir(parents=True, exist_ok=True)
    PROPOSAL_PATH.write_text(json.dumps(proposals, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"\nFull proposals written to {PROPOSAL_PATH.relative_to(ROOT)}")
    return 0


def registry_fields(candidate: dict, existing: dict, branches: list[str]) -> dict:
    """Map a registry entry onto our schema. Only ever verified facts."""
    address = candidate.get("forretningsadresse") or candidate.get("postadresse") or {}
    fields: dict = {
        "legal_name": candidate.get("navn"),
        "org_nr": candidate.get("organisasjonsnummer"),
    }
    homepage = candidate.get("hjemmeside")
    # The registry's homepage field goes stale (it still lists aztek.no for the
    # entity that now trades as Accelerate at Iver), so a website we already
    # resolved is never overwritten. We only report the disagreement.
    if homepage:
        url = homepage if homepage.startswith("http") else f"https://{homepage}"
        known = existing.get("website")
        if not known:
            fields["website"] = url
        elif url.rstrip("/") != known.rstrip("/"):
            print(f"     registry homepage differs: {url} (keeping {known})")
    main = [address["kommune"]] if address.get("landkode") == "NO" and address.get("kommune") else []
    cities = main + sorted(set(branches) - set(main))
    if cities:
        fields["office_cities"] = [city.title() for city in cities]
    employees = candidate.get("antallAnsatte")
    if employees is not None:
        fields["brreg_employees"] = employees
    else:
        # The registry no longer publishes a headcount: keeping the old one
        # would present a withdrawn figure as current.
        fields["brreg_employees"] = fields["brreg_employees_as_of"] = None
    as_of = candidate.get("registreringsdatoAntallAnsatteEnhetsregisteret") or candidate.get(
        "registreringsdatoAntallAnsatteNAVAaregisteret"
    )
    if as_of and employees is not None:
        fields["brreg_employees_as_of"] = as_of
    if existing.get("org_nr_is_acquirer"):
        # The acquirer's history is not the listed company's history.
        return fields
    if candidate.get("stiftelsesdato"):
        fields["founded"] = candidate["stiftelsesdato"]
    former = [h.get("navn") for h in candidate.get("historiskeNavn") or [] if h.get("navn")]
    if former:
        fields["former_names"] = former
    return fields


def cmd_refresh(args: argparse.Namespace) -> int:
    updates = flagged = 0
    for path, record in load_companies(args.id):
        if PENTEST_VIEW and args.all and not record.get("pentest_only_reason"):
            continue
        org_nr = record.get("org_nr")
        if not org_nr:
            print(f"skip {record['id']}: no org_nr pinned yet")
            continue
        try:
            candidate = json.loads(_fetch(f"{API}/{org_nr}"))
        except urllib.error.HTTPError as exc:
            print(f"ERROR {record['id']}: registry returned {exc.code} for org.nr {org_nr}")
            continue

        alerts = registry_alerts(candidate)
        deleted_on = candidate.get("slettedato")
        if alerts and not (deleted_on and record.get("registry_deleted_on") == deleted_on):
            flagged += 1
            print(f"ALERT {record['id']} ({org_nr}): {', '.join(alerts)}. A human must re-check this row")
        if deleted_on:
            # A deleted entity returns almost no fields. Record the deletion and
            # leave the rest of the row for a human to resolve.
            fields = {"registry_deleted_on": deleted_on}
        else:
            fields = registry_fields(candidate, record, workplaces(org_nr))
        changed = {k: v for k, v in fields.items() if record.get(k) != v}
        source_url = f"{API}/{org_nr}"
        entry = {"url": source_url, "type": "registry", "checked": args.checked}
        for source in record["sources"]:
            if source["url"] == source_url:
                source.update(entry)
                break
        else:
            record["sources"].append(entry)

        if changed:
            updates += 1
            print(f"DIFF {record['id']}: " + ", ".join(f"{k}={v}" for k, v in changed.items()))
        else:
            print(f"ok   {record['id']}: registry unchanged")
        if args.write and (changed or not args.only_changed):
            # An unchanged row is still a check, so its registry source gets the new date
            # unless that would bury the real changes of a scheduled run.
            record.update(changed)
            record = {key: value for key, value in record.items() if value is not None}
            path.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    if updates and not args.write:
        print(f"\n{updates} record(s) differ. Re-run with --write to apply.")
    elif args.write:
        print(f"\n{updates} record(s) written.")
    if flagged:
        print(f"{flagged} record(s) need a human: see the ALERT lines above.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=["propose", "refresh"])
    parser.add_argument("--id", help="limit to one company id")
    parser.add_argument("--all", action="store_true", help="process every company")
    parser.add_argument("--write", action="store_true", help="apply refresh changes to disk")
    parser.add_argument("--only-changed", action="store_true", help="leave rows without changes untouched")
    parser.add_argument(
        "--checked",
        default=time.strftime("%Y-%m-%d"),
        help="value to record as the source check date (default: today)",
    )
    args = parser.parse_args()
    if not args.id and not args.all:
        parser.error("pass --all or --id <id>")
    return cmd_propose(args) if args.mode == "propose" else cmd_refresh(args)


if __name__ == "__main__":
    raise SystemExit(main())
