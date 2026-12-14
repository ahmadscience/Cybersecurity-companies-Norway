import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from scripts import build, enrich_brreg, validate
from argparse import Namespace


class DirectoryTests(unittest.TestCase):
    def test_deleted_entity_requires_review_even_when_registry_returns_success(self):
        args = Namespace(id="example", quiet=True, write=True, checked="2026-12-14")
        record = {"id": "example", "org_nr": "123456789"}
        output = io.StringIO()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "example.json")
            with patch.object(enrich_brreg, "load_companies", return_value=[(path, record)]), \
                    patch.object(enrich_brreg, "_fetch", return_value={"slettedato": "2026-12-03"}), \
                    redirect_stdout(output):
                self.assertEqual(enrich_brreg.cmd_refresh(args), 1)
            self.assertFalse(path.exists())
            self.assertIn("slettedato=2026-12-03", output.getvalue())

    def test_crowd_pool_does_not_boost_staff_rank(self):
        row = {"name": "Example", "security_staff_basis": "crowd-platform", "security_staff": 500}
        self.assertIsNone(build.in_house_staff(row))
        self.assertEqual(build.rank_key(row), build.rank_key({"name": "Example"}))
        self.assertEqual(build.in_house_staff({"security_staff": 0}), 0)

    def test_short_lists_have_no_overflow_label(self):
        row = {"capabilities": ["cloud-security"]}
        self.assertNotIn("service-more", build.capabilities_cell(row, True))

    def test_registry_total_rejected_as_estimate(self):
        row = {
            "id": "example", "name": "Example", "category": "international",
            "office_in_norway": False, "verification": "partial",
            "last_verified": "2026-01-01", "capabilities": ["cloud-security"],
            "brreg_employees": 12, "security_staff": 12, "security_staff_basis": "estimate",
            "security_staff_source": "https://example.org/", "security_staff_is_minimum": True,
            "sources": [{"type": "estimate", "url": "https://example.org/",
                         "checked": "2026-01-01", "note": "Maintainer estimate"}],
        }
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "example.json").write_text(json.dumps(row))
            with patch.object(validate, "COMPANY_DIR", Path(tmp)), patch.object(validate, "errors", []), \
                    patch.object(validate, "warnings", []), patch("sys.argv", ["validate", "--today", "2026-01-01"]), \
                    redirect_stdout(io.StringIO()):
                self.assertEqual(validate.main(), 1)
                self.assertTrue(any("whole-entity" in msg for msg in validate.errors))

    def test_correction_links_and_staff_filter(self):
        records = build.load_companies()
        links, rows = [], []

        class Table(HTMLParser):
            def handle_starttag(self, tag, attrs):
                attrs = dict(attrs)
                if tag == "a" and attrs.get("aria-label", "").startswith("Suggest a correction for "):
                    links.append(parse_qs(urlsplit(attrs["href"]).query))
                if tag == "tr" and attrs.get("class") == "data-row":
                    rows.append(attrs)

        Table().feed(build.site_rows(records, date.today(), {}))
        self.assertEqual(len(links), len(records))
        self.assertEqual(len(rows), len(records))
        for company, link, row in zip(records, links, rows):
            self.assertEqual(link["company"], [company["name"]])
            self.assertEqual(link["template"], ["update-company.yml"])
            expected = company.get("security_staff_basis") in {"company-site", "attestation", "estimate"}
            self.assertEqual(row["data-has-staff"], str(expected).lower())
