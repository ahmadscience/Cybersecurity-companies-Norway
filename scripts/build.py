#!/usr/bin/env python3
"""Generate every published file from the dataset. Standard library only.

    data/companies/*.json  ->  README.md
                            ->  site/index.html, site/llms.txt, site/sitemap.xml
                            ->  export/companies.{csv,json,yaml}, export/README.md

Usage:
    python3 scripts/build.py
    python3 scripts/build.py --check     # exit 1 if the output is stale
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from collections import Counter
from datetime import date
from html import escape
from pathlib import Path

from config import PENTEST_VIEW, REPO, SIBLING_REPO, SIBLING_URL, SITE_URL, TEXT

ROOT = Path(__file__).resolve().parent.parent
COMPANY_DIR = ROOT / "data" / "companies"
TEMPLATE_DIR = ROOT / "templates"
FIELDS = list(json.loads((ROOT / "data" / "schema.json").read_text(encoding="utf-8"))["properties"])
ISSUES = f"https://github.com/{REPO}/issues/new?template="

SERVICE_LABELS = {
    "penetration-testing": "Penetration testing",
    "red-teaming": "Red teaming",
    "purple-teaming": "Purple teaming",
    "social-engineering": "Social engineering",
    "vulnerability-assessment": "Vulnerability assessment",
    "vulnerability-management": "Vulnerability management",
    "automated-pentesting": "Automated pentesting / BAS",
    "attack-surface-management": "Attack surface management",
    "bug-bounty-platform": "Bug bounty platform",
    "crowdsourced-testing": "Crowdsourced testing",
    "physical-security": "Physical security",
    "crypto-blockchain-audit": "Crypto / blockchain audit",
    "ai-security": "AI security",
    "application-security": "Application security",
    "api-security": "API security",
    "mobile-security": "Mobile security",
    "code-review": "Secure code review",
    "secure-development": "Secure development",
    "devsecops": "DevSecOps",
    "security-architecture": "Security architecture",
    "soc": "SOC / MDR",
    "incident-response": "Incident response",
    "crisis-management": "Crisis management / preparedness",
    "threat-intelligence": "Threat intelligence",
    "threat-hunting": "Threat hunting",
    "digital-forensics": "Digital forensics",
    "malware-analysis": "Malware analysis",
    "endpoint-security": "Endpoint security",
    "network-security": "Network security",
    "email-security": "Email security",
    "identity-access-management": "Identity and access management",
    "pki": "PKI / certificate services",
    "data-security": "Data protection / DLP",
    "backup-recovery": "Backup and recovery",
    "cloud-security": "Cloud security",
    "ot-ics-security": "OT / ICS security",
    "iot-security": "IoT security",
    "container-security": "Container / Kubernetes security",
    "security-audit": "Security audit",
    "compliance": "Compliance",
    "risk-management": "Risk management",
    "privacy-gdpr": "Privacy / GDPR",
    "nis2-dora": "NIS2 / DORA readiness",
    "vciso": "Virtual CISO",
    "security-training": "Security training",
    "awareness-training": "Awareness training",
    "tabletop-exercises": "Tabletop exercises",
}

# The list order: Norwegian location first, then where the group is based.
SECTIONS = [
    ("norwegian", "Norwegian companies",
     "Headquartered in Norway, or locally owned, with a registered Norwegian entity or address."),
    ("nordic", "Nordic groups in Norway",
     "Headquartered in Denmark, Finland, Iceland or Sweden, with a Norwegian entity."),
    ("international", "International groups in Norway",
     "Headquartered outside the Nordics, with a Norwegian entity."),
    ("abroad", "No Norwegian entity found",
     "These may serve Norway from abroad. Check who signs the contract and where support is based."),
]

DELIVERY_LABELS = {
    "in-house": "own staff",
    "mixed": "own staff and partners",
    "partner-network": "partners",
    "unknown": "not established",
}

# Services and cities shown in a table cell before the rest collapse into "+N".
MAX_SERVICES = 4
MAX_CITIES = 3


def pretty_legal(name: str) -> str:
    """Registry names are shouty; make them readable without mangling AS/ASA."""
    if not name or not name.isupper():
        return name
    words = []
    for word in name.split():
        stripped = word.strip(".,&")
        # Short tokens are acronyms (IT, EDB, DNV) or legal forms (AS, ASA) and stay uppercase.
        keep = len(stripped) <= 4 or not stripped.isalpha()
        words.append(word if keep else word.capitalize())
    return " ".join(words)


def section_of(record: dict) -> str:
    return record["category"] if record["office_in_norway"] else "abroad"


def rank_key(record: dict) -> tuple[int, str]:
    """Norwegian location first, then A to Z. Size and services play no part."""
    order = [key for key, _, _ in SECTIONS]
    return order.index(section_of(record)), record["name"].casefold()


def load_companies() -> list[dict]:
    records = (json.loads(path.read_text(encoding="utf-8")) for path in COMPANY_DIR.glob("*.json"))
    return sorted(records, key=rank_key)


def shorten(items: list[str], limit: int) -> tuple[list[str], int]:
    """The items to show, and how many are left out."""
    return items[:limit], max(0, len(items) - limit)


def domain(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url).split("/")[0]


def headcount(record: dict) -> tuple[int, str, str] | None:
    """(figure, origin, date): the company's own number, else the registry's."""
    if "employees_total" in record:
        return record["employees_total"], "company", record["employees_as_of"]
    if "brreg_employees" in record:
        return record["brreg_employees"], "registry", record["brreg_employees_as_of"]
    return None


def legal_name(record: dict) -> str:
    """The registered name, unless it is only the display name plus AS."""
    legal = record.get("legal_name", "")
    plain = re.sub(r"\s+(AS|ASA)$", "", legal, flags=re.I)
    return "" if plain.casefold() == record["name"].casefold() else pretty_legal(legal)


def subtitle(record: dict) -> str:
    """Legal and former names, when they add something to the display name."""
    bits = []
    if legal_name(record):
        bits.append(legal_name(record))
    former, rest = shorten(record.get("former_names", []), 2)
    if former:
        bits.append("formerly " + ", ".join(map(pretty_legal, former)) + (f" and {rest} more" if rest else ""))
    return " · ".join(filter(None, bits))


# ---- README -----------------------------------------------------------------

def readme_row(record: dict) -> str:
    company = f"**{record['name']}**"
    if record["verification"] != "verified":
        company += f" ({record['verification']})"
    if legal_name(record):
        company += f"<br><sub>{legal_name(record)}</sub>"
    if "website" in record:
        company += f"<br>[{domain(record['website'])}]({record['website']})"

    cities, rest = shorten(record.get("office_cities", []), MAX_CITIES)
    location = ", ".join(cities) + (f" +{rest}" if rest else "") or "None found"

    services, rest = shorten([SERVICE_LABELS[s] for s in record["services"]], MAX_SERVICES)
    offer = ", ".join(services) + (f" +{rest}" if rest else "") or "Not confirmed"

    staff = headcount(record)
    employees = f"{staff[0]:,}<br><sub>{staff[1]}</sub>" if staff else "Not stated"
    cells = [company, location, offer, employees, record.get("org_nr", "None"), record["last_verified"]]
    return "| " + " | ".join(cell.replace("|", "\\|") for cell in cells) + " |"


def readme_tables(sections: list[tuple[str, str, str, list[dict]]]) -> str:
    out = []
    for _, title, note, rows in sections:
        out += [f"### {title} ({len(rows)})", "", note, "",
                "| Company | Location in Norway | Services | Employees | Org. no. | Last checked |",
                "| --- | --- | --- | --- | --- | --- |", *map(readme_row, rows), ""]
    return "\n".join(out).rstrip()


# ---- website ----------------------------------------------------------------

def staleness(verified: str, today: date) -> tuple[str, str]:
    """The dot's CSS state and the wording of its tooltip."""
    days = (today - date.fromisoformat(verified)).days
    if days <= 182:
        return "fresh", "within 6 months"
    return ("aging", "6 to 12 months ago") if days <= 365 else ("stale", "over 12 months ago")


def tags(labels: list[str]) -> str:
    shown, rest = shorten(labels, MAX_SERVICES)
    return ('<div class="services">' + "".join(f'<span class="service-tag">{label}</span>' for label in shown)
            + (f'<span class="service-more">+{rest} more</span>' if rest else "") + "</div>")


def detail_blocks(record: dict) -> str:
    """Everything a reader needs to audit the row."""
    facts = [(label, record.get(key)) for label, key in (
        ("Legal name", "legal_name"), ("Org. no.", "org_nr"), ("Registered", "founded"),
        ("Registry entity deleted", "registry_deleted_on"), ("Former names", "former_names"),
        ("Municipalities", "office_cities"), ("Certifications", "certifications"),
        ("Company headcount", "employees_total"), ("Headcount note", "employees_note"),
        ("Registry headcount", "brreg_employees"), ("Delivery note", "delivery_note"))]
    facts.insert(6, ("Services", [SERVICE_LABELS[s] for s in record["services"]]))
    facts.append(("Verification", f"{record['verification']}, {record.get('verified_by', 'reviewer not recorded')}"))
    if not PENTEST_VIEW:
        facts.append(("Also listed in", "the pentest list" if record.get("pentest_list") else None))
    facts.append(("Not in the full list", record.get("pentest_only_reason")))
    items = "".join(
        f"<li>{label}: {escape(', '.join(value) if isinstance(value, list) else str(value))}</li>"
        for label, value in facts if value not in (None, []))
    sources = "".join(
        f'<li><a href="{escape(s["url"])}" rel="noopener">{escape(s["url"])}</a> '
        f'<span class="src-type">{s["type"]}, checked {s["checked"]}'
        + (f'. {escape(s["note"])}' if "note" in s else "") + "</span></li>" for s in record["sources"])
    blocks = [("Notes", f"<p>{escape(record['notes'])}</p>")] if "notes" in record else []
    blocks += [("Record", f"<ul>{items}</ul>"), ("Sources", f"<ul>{sources}</ul>")]
    return "".join(f'<div class="detail-block"><h4>{title}</h4>{body}</div>' for title, body in blocks)


def site_row(record: dict, today: date) -> str:
    name = escape(record["name"])
    company = (f'<button type="button" class="expand" aria-expanded="false" '
               f'aria-controls="detail-{record["id"]}">{name}</button>')
    if record["verification"] != "verified":
        company += f' <span class="chip chip-flag" title="See the notes">{record["verification"]}</span>'
    if subtitle(record):
        company += f'<span class="company-meta">{escape(subtitle(record))}</span>'
    if "website" in record:
        company += (f'<a class="company-site" href="{escape(record["website"])}" rel="noopener">'
                    f'{escape(domain(record["website"]))}</a>')
    if "pentest_only_reason" not in record and record.get("pentest_list"):
        company += f'<a class="company-site" href="{SIBLING_URL}#{record["id"]}">{TEXT["SIBLING_LINK"]}</a>'

    cities, rest = shorten(record.get("office_cities", []), MAX_CITIES)
    location = (f'<span class="yes">{", ".join(cities)}</span>'
                + (f'<span class="as-of">+{rest} more</span>' if rest else "")
                if cities else '<span class="muted">none found</span>')

    offer = f'<p class="specialty">{escape(record["specialty"])}</p>' if "specialty" in record else ""
    offer += (tags([SERVICE_LABELS[s] for s in record["services"]]) if record["services"]
              else '<span class="muted">not confirmed</span>')
    if "delivery" in record:
        offer += f'<span class="as-of">delivered by {DELIVERY_LABELS[record["delivery"]]}</span>'

    staff = headcount(record)
    employees = (f'<span class="num-strong">{staff[0]:,}</span>'
                 f'<span class="as-of">{staff[1]}</span><span class="as-of">{staff[2]}</span>' if staff
                 else '<span class="muted">not stated</span>')
    org = f'<code>{record["org_nr"]}</code>' if "org_nr" in record else '<span class="muted">none</span>'
    if "founded" in record:
        org += f'<span class="as-of">founded {record["founded"][:4]}</span>'
    state, age = staleness(record["last_verified"], today)
    checked = f'<span class="dot dot-{state}" title="Checked {age}"></span> {record["last_verified"]}'

    data = {
        "section": section_of(record),
        "services": " ".join(record["services"]),
        "cities": "|".join(record.get("office_cities", [])),
        "employees": staff[0] if staff else "",
        "verification": record["verification"],
    }
    attrs = "".join(f' data-{key}="{escape(str(value))}"' for key, value in data.items())
    cells = "".join(f'<td data-label="{label}">{body}</td>' for label, body in (
        ("Company", company), ("Location in Norway", location), ("Services", offer),
        ("Employees", employees), ("Org. no.", org), ("Last checked", checked)))
    return (f'<tr class="data-row" id="{record["id"]}"{attrs}>{cells}</tr>\n'
            f'<tr class="detail-row is-hidden" id="detail-{record["id"]}"><td colspan="6">'
            f'<div class="detail-grid">{detail_blocks(record)}</div></td></tr>')


def site_tables(sections: list[tuple[str, str, str, list[dict]]], today: date) -> str:
    columns = (("name", "Company"), ("location", "Location in Norway"), ("services", "Services"),
               ("employees", "Employees"), ("org", "Org. no."), ("checked", "Last checked"))
    head = "".join(f'<th scope="col" class="col-{key}" data-key="{key}">'
                   f'<button type="button" class="sort">{label}</button></th>' for key, label in columns)
    return "\n".join(
        f'<section class="tier" id="{key}">\n'
        f'<h2 class="section-heading">{title} <span class="count">{len(rows)}</span></h2>\n'
        f'<p class="tier-note">{note}</p>\n<div class="table-scroll"><table class="companies">'
        f'<caption class="visually-hidden">{title}, A to Z</caption>\n<thead><tr>{head}</tr></thead>\n<tbody>\n'
        + "\n".join(site_row(record, today) for record in rows) + "\n</tbody></table></div>\n</section>"
        for key, title, note, rows in sections)


def options(pairs) -> str:
    return "\n".join(f'<option value="{escape(value)}">{escape(label)}</option>' for value, label in pairs)


def json_ld(records: list[dict], description: str, last_updated: str) -> str:
    """schema.org data: the dataset, and each company as a list item."""
    author = {"@type": "Person", "name": "Ahmad Abdur Rehman", "url": "https://ahmad.science/",
              "sameAs": "https://www.linkedin.com/in/ahmadscience/"}

    def organization(record: dict) -> dict:
        entry = {"@type": "Organization", "name": record["name"], "url": record.get("website"),
                 "legalName": record.get("legal_name"), "description": record.get("specialty"),
                 "knowsAbout": [SERVICE_LABELS[s] for s in record["services"]]}
        if "org_nr" in record:
            entry["identifier"] = {"@type": "PropertyValue", "propertyID": "organisasjonsnummer",
                                   "value": record["org_nr"]}
        if record["office_in_norway"]:
            entry["address"] = {"@type": "PostalAddress", "addressCountry": "NO",
                                "addressLocality": record["office_cities"][0]}
        return {key: value for key, value in entry.items() if value}

    graph = [{
        "@type": "Dataset", "@id": f"{SITE_URL}#dataset", "name": TEXT["HEADLINE"], "description": description,
        "url": SITE_URL, "sameAs": f"https://github.com/{REPO}", "keywords": TEXT["KEYWORDS"],
        "license": "https://creativecommons.org/licenses/by/4.0/", "isAccessibleForFree": True,
        "creator": author, "dateModified": last_updated, "spatialCoverage": "Norway",
        "isBasedOn" if PENTEST_VIEW else "hasPart": f"{SIBLING_URL}#dataset",
        "distribution": [
            {"@type": "DataDownload", "encodingFormat": mime, "contentUrl": f"{SITE_URL}export/companies.{ext}"}
            for ext, mime in (("csv", "text/csv"), ("json", "application/json"), ("yaml", "application/yaml"))],
    }, {
        "@type": "ItemList", "name": TEXT["HEADLINE"], "numberOfItems": len(records),
        "itemListElement": [{"@type": "ListItem", "position": i, "item": organization(record)}
                            for i, record in enumerate(records, 1)],
    }]
    text = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False, separators=(",", ":"))
    return text.replace("</", "<\\/")


# ---- exports ----------------------------------------------------------------

YAML_KEYWORDS = {"true", "false", "null", "yes", "no", "on", "off", "~", ""}

# Scalars YAML would reinterpret if left plain. Dates would become Date objects
# and digit strings would become integers, so the YAML export would silently
# disagree with the JSON export about types: an org_nr that arrives as a
# number breaks anyone joining on it. Anything matching these is quoted to keep
# the export type-faithful.
YAML_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}([T ].*)?$")
YAML_NUMBER = re.compile(r"^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$")


def yaml_scalar(value) -> str:
    """Render a scalar, quoting whenever it could be read as anything else."""
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    text = value
    needs_quotes = (
        text.strip() != text
        or text.lower() in YAML_KEYWORDS
        or text[0] in "-?:,[]{}#&*!|>'\"%@`"
        or ": " in text
        or " #" in text
        or any(char in text for char in "\n\t\"'")
        or YAML_DATE.match(text) is not None
        or YAML_NUMBER.match(text) is not None
    )
    return json.dumps(text, ensure_ascii=False) if needs_quotes else text


def yaml_lines(value, indent: int) -> list[str]:
    """Emit YAML as lines with explicit indentation.

    Mechanical and boring on purpose: this handles exactly the shapes the
    dataset uses (scalars, lists of scalars, lists of flat maps), and CI parses
    the result with a real YAML parser so a mistake here cannot ship.
    """
    pad = " " * indent
    lines: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(item, list) and item:
                lines.append(f"{pad}{key}:")
                lines.extend(yaml_lines(item, indent + 2))
            else:
                lines.append(f"{pad}{key}: {'[]' if item == [] else yaml_scalar(item)}")
        return lines
    for item in value:
        if isinstance(item, dict):
            nested = yaml_lines(item, indent + 2)
            lines.append(f"{pad}- {nested[0][indent + 2:]}")
            lines.extend(nested[1:])
        else:
            lines.append(f"{pad}- {yaml_scalar(item)}")
    return lines


def flat_row(record: dict) -> dict:
    row = {}
    for key, value in record.items():
        if key == "sources":
            row[key] = "; ".join(f'{s["url"]} ({s["type"]}, {s["checked"]})' for s in value)
        elif isinstance(value, list):
            row[key] = "; ".join(value)
        else:
            row[key] = str(value).lower() if isinstance(value, bool) else value
    return row


def csv_text(records: list[dict]) -> str:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=FIELDS, lineterminator="\n")
    writer.writeheader()
    writer.writerows(map(flat_row, records))
    return buffer.getvalue()


def render(template: str, values: dict) -> str:
    """Fill {{KEY}} placeholders. An unknown key is an error, not a gap on the page."""
    return re.sub(r"\{\{(\w+)\}\}", lambda match: str(values[match[1]]), template)


def outputs(records: list[dict], today: date) -> dict[Path, str]:
    """Every generated file and its content."""
    # From the data, never the clock, or --check would go stale overnight.
    last_updated = max(max(r["last_verified"], *(s["checked"] for s in r["sources"])) for r in records)
    sections = [(key, title, note, [r for r in records if section_of(r) == key]) for key, title, note in SECTIONS]
    cities = Counter(city for r in records for city in r.get("office_cities", []))
    services = Counter(service for r in records for service in r["services"])
    values = {
        "TOTAL": len(records),
        "WITH_OFFICE": sum(r["office_in_norway"] for r in records),
        "WITH_ORG_NR": sum("org_nr" in r for r in records),
        "WITH_HEADCOUNT": sum(headcount(r) is not None for r in records),
        "VERIFIED": sum(r["verification"] == "verified" for r in records),
        **{f"COUNT_{key.upper()}": len(rows) for key, _, _, rows in sections},
        "CITIES": len(cities),
        "TOP_CITIES": ", ".join(f"{city} ({n})" for city, n in cities.most_common(6)),
        "TOP_SERVICES": ", ".join(f"{SERVICE_LABELS[s].lower() if s != 'soc' else 'SOC / MDR'} ({n})"
                                  for s, n in services.most_common(6)),
        "LAST_UPDATED": last_updated,
        # shields.io splits a badge on single dashes, so a date needs them doubled.
        "LAST_UPDATED_BADGE": last_updated.replace("-", "--"),
        "REPO": REPO, "SITE_URL": SITE_URL, "SIBLING_REPO": SIBLING_REPO, "SIBLING_URL": SIBLING_URL,
        "ISSUES": ISSUES,
    }
    values |= {key: text.format(**values) for key, text in TEXT.items()}

    def source(name: str) -> str:
        path = TEMPLATE_DIR / name
        # The support block is optional: only one of the two directories has it.
        return path.read_text(encoding="utf-8").rstrip() if path.exists() or "support" not in name else ""

    values |= {
        "SUPPORT": source("support.html"),
        "README_SUPPORT": f"\n{source('support.md')}\n" if source("support.md") else "",
        "README_TABLES": readme_tables(sections),
        "RENAMES": "\n".join(
            f"- **{r['name']}**: {' → '.join(map(pretty_legal, r['former_names'] + [r['legal_name']]))}"
            for r in records if "former_names" in r),
        "CSS": f"{source('site.css')}\n{source('support.css')}".rstrip(),
        "JS": source("site.js"),
        "JSON_LD": json_ld(records, values["DESCRIPTION"], last_updated),
        "SITE_TABLES": site_tables(sections, today),
        "SERVICE_OPTIONS": options((s, SERVICE_LABELS[s]) for s in sorted(services, key=SERVICE_LABELS.get)),
        "CITY_OPTIONS": options((c, f"{c} ({n})") for c, n in sorted(cities.items())),
        "LLMS_LIST": "\n".join(
            f"\n## {title}\n\n" + "\n".join(
                f"- [{r['name']}]({r.get('website', SITE_URL + '#' + r['id'])}): "
                + "; ".join(filter(None, [
                    r.get("specialty", "").rstrip("."),
                    ", ".join(shorten(r.get("office_cities", []), MAX_CITIES)[0]),
                    "org.nr " + r["org_nr"] if "org_nr" in r else "",
                    "" if r["verification"] == "verified" else r["verification"]]))
                for r in rows)
            for _, title, _, rows in sections),
    }

    def fill(name: str) -> str:
        return render(source(name), values) + "\n"

    exports = {
        "generated": last_updated,
        "count": len(records),
        "license": "CC BY 4.0",
        "attribution": "Started in 2023 by Ahmad Abdur Rehman (https://ahmad.science/).",
        "source_repository": f"https://github.com/{REPO}",
        "related_dataset": f"https://github.com/{SIBLING_REPO}",
        "methodology": f"https://github.com/{REPO}/blob/main/docs/methodology.md",
        "companies": records,
    }
    return {
        ROOT / "README.md": fill("README.md.tmpl"),
        ROOT / "site" / "index.html": fill("site.html.tmpl"),
        ROOT / "site" / "llms.txt": fill("llms.txt.tmpl"),
        ROOT / "site" / "sitemap.xml": (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"  <url><loc>{SITE_URL}</loc><lastmod>{last_updated}</lastmod></url>\n</urlset>\n"),
        ROOT / "export" / "README.md": fill("export.md.tmpl"),
        ROOT / "export" / "companies.csv": csv_text(records),
        ROOT / "export" / "companies.json": json.dumps(exports, indent=2, ensure_ascii=False) + "\n",
        ROOT / "export" / "companies.yaml": "\n".join(yaml_lines(exports, 0)) + "\n",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--check", action="store_true", help="fail if any generated file is out of date")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="override today (YYYY-MM-DD)")
    args = parser.parse_args()

    files = outputs(load_companies(), args.today)
    stale = [path for path, content in files.items()
             if not path.exists() or path.read_text(encoding="utf-8") != content]
    for path in stale:
        if not args.check:
            path.write_text(files[path], encoding="utf-8")
        print(f"{'stale' if args.check else 'wrote'} {path.relative_to(ROOT)}")
    if args.check and stale:
        print("run: python3 scripts/build.py")
        return 1
    print(f"{len(files)} generated files are up to date")
    return 0


if __name__ == "__main__":
    sys.exit(main())
