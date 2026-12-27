#!/usr/bin/env python3
"""Validate the dataset. Standard library only, exits non-zero on any problem.

Field names, types, enums and patterns come from data/schema.json, so they are
written down once. The rules that span several fields are below.

Usage:
    python3 scripts/validate.py
    python3 scripts/validate.py --strict    # treat warnings as failures
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

from config import PENTEST_VIEW

ROOT = Path(__file__).resolve().parent.parent
COMPANY_DIR = ROOT / "data" / "companies"
SCHEMA = json.loads((ROOT / "data" / "schema.json").read_text(encoding="utf-8"))

TYPES = {"string": str, "integer": int, "boolean": bool, "array": list, "object": dict, "null": type(None)}
DATE = "^[0-9]{4}-[0-9]{2}-[0-9]{2}$"
TESTING = {"penetration-testing", "red-teaming"}
MARKETING = re.compile(
    r"\b(leading|world[- ]class|best[- ]in[- ]class|premier|unrivall?ed|number one|top-rated|award-winning)\b", re.I)


def schema_errors(value, schema: dict, where: str) -> list[str]:
    """Check a value against the subset of JSON Schema that data/schema.json uses."""
    if "enum" in schema and value not in schema["enum"]:
        return [f"{where}: {value!r} is not an allowed value"]
    kinds = schema.get("type", [])
    kinds = [kinds] if isinstance(kinds, str) else kinds
    if kinds and not any(type(value) is TYPES[kind] for kind in kinds):
        return [f"{where}: expected {' or '.join(kinds)}, got {value!r}"]
    problems = []
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            problems.append(f"{where}: {value!r} does not match {schema['pattern']}")
        elif schema.get("pattern") == DATE:
            try:
                date.fromisoformat(value)
            except ValueError:
                problems.append(f"{where}: invalid calendar date {value!r}")
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", len(value)):
            problems.append(f"{where}: length {len(value)} is out of range")
        if "\u2014" in value or " -- " in value:
            problems.append(f"{where}: use a comma, colon or full stop instead of an em dash")
    elif isinstance(value, int) and value < schema.get("minimum", value):
        problems.append(f"{where}: {value} is below {schema['minimum']}")
    elif isinstance(value, list):
        if len(value) < schema.get("minItems", 0):
            problems.append(f"{where}: needs at least {schema['minItems']} item(s)")
        for index, item in enumerate(value):
            problems += schema_errors(item, schema["items"], f"{where}[{index}]")
    elif isinstance(value, dict):
        fields = schema["properties"]
        problems += [f"{where}: missing {key}" for key in schema["required"] if key not in value]
        problems += [f"{where}: unknown field {key}" for key in value if key not in fields]
        for key in value.keys() & fields.keys():
            problems += schema_errors(value[key], fields[key], f"{where}.{key}")
    return problems


def row_problems(record: dict, today: date) -> tuple[list[str], list[str]]:
    """Rules that span more than one field. Returns (errors, warnings)."""
    errors, warnings = [], []
    get = record.get
    services, verification = record["services"], record["verification"]

    if len(services) != len(set(services)):
        errors.append("duplicate services")
    if not services and (verification == "verified" or not get("notes")):
        errors.append("no services: explain why in notes and do not mark the row verified")
    if TESTING & set(services) and not get("pentest_list"):
        errors.append("publishes penetration testing or red teaming, so pentest_list must be true")
    if get("pentest_list") and not TESTING & set(services) and not get("notes"):
        errors.append("in the pentest list without a testing service: explain why in notes")
    if PENTEST_VIEW and not get("pentest_list"):
        errors.append("rows in the penetration testing directory need pentest_list: true")
    if get("pentest_only_reason") and not PENTEST_VIEW:
        errors.append("pentest_only_reason rows do not belong in the full directory")

    if record["office_in_norway"] and not get("office_cities"):
        errors.append("office_in_norway is true but office_cities is empty")
    if get("registry_deleted_on") and (record["office_in_norway"] or verification == "verified"):
        errors.append("the registered entity is deleted: it cannot be an office or marked verified")
    if get("org_nr_is_acquirer") and (get("founded") or get("former_names")):
        errors.append("founded and former_names would be the acquirer's history, not this company's")
    if get("org_nr") and not get("legal_name"):
        errors.append("org_nr is set but legal_name is missing")

    urls = {source["url"] for source in record["sources"]}
    if get("employees_total") is not None and get("employees_source") not in urls:
        errors.append("employees_total needs an employees_source that is listed in sources")
    if get("delivery") and get("delivery_source") not in urls:
        errors.append("delivery needs a delivery_source that is listed in sources")
    if get("delivery") in {"mixed", "partner-network"} and not get("delivery_note"):
        errors.append("delivery_note must say how a mixed or partner delivery model was established")
    if len(urls) != len(record["sources"]):
        errors.append("the same source URL is listed twice")
    if all(source["type"] == "seed-list" for source in record["sources"]):
        warnings.append("only seed-list sources, no primary source yet")
    if MARKETING.search(get("specialty") or ""):
        warnings.append("specialty contains marketing language")

    age = (today - date.fromisoformat(record["last_verified"])).days
    if age < 0:
        errors.append("last_verified is in the future")
    elif age > 730:
        errors.append("last_verified is more than 24 months old")
    elif age > 365:
        warnings.append("last_verified is more than 12 months old")
    return errors, warnings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--strict", action="store_true", help="fail on warnings too")
    parser.add_argument("--today", type=date.fromisoformat, default=date.today(), help="override today (YYYY-MM-DD)")
    args = parser.parse_args()

    errors: list[str] = []
    warnings: list[str] = []
    org_numbers: dict[str, str] = {}
    paths = sorted(COMPANY_DIR.glob("*.json"))
    if not paths:
        errors.append(f"no company files found in {COMPANY_DIR}")

    for path in paths:
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"{path.name}: invalid JSON ({exc})")
            continue
        problems = schema_errors(record, SCHEMA, path.name)
        if problems:
            errors += problems
            continue
        if path.stem != record["id"]:
            errors.append(f"{path.name}: file name does not match id {record['id']!r}")
        org_nr = record.get("org_nr")
        if org_nr and org_numbers.setdefault(org_nr, path.name) != path.name:
            errors.append(f"{path.name}: org_nr {org_nr} is already used by {org_numbers[org_nr]}")
        row_errors, row_warnings = row_problems(record, args.today)
        errors += [f"{path.name}: {message}" for message in row_errors]
        warnings += [f"{path.name}: {message}" for message in row_warnings]

    for message in warnings:
        print(f"warning: {message}")
    for message in errors:
        print(f"ERROR:   {message}")
    print(f"{len(paths)} companies: {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors or (args.strict and warnings) else 0


if __name__ == "__main__":
    sys.exit(main())
