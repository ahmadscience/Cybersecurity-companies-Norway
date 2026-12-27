"""Tests for the rules and for defects that once reached the published lists.

Standard library only, no network.

    python3 -m unittest discover -s tests
"""

import ast
import contextlib
import copy
import errno
import io
import json
import re
import socket
import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import build  # noqa: E402
import enrich_brreg  # noqa: E402
import linkcheck  # noqa: E402
import validate  # noqa: E402

TODAY = date(2026, 1, 2)
ROW = {
    "id": "example", "name": "Example", "legal_name": "EXAMPLE AS", "category": "norwegian",
    "org_nr": "999999999", "office_in_norway": True, "office_cities": ["Oslo"],
    "services": ["penetration-testing"], "pentest_list": True,
    "verification": "verified", "last_verified": "2026-01-01",
    "sources": [{"url": "https://example.no", "type": "company-site", "checked": "2026-01-01"}],
}
ENTITY = {"navn": "EXAMPLE AS", "organisasjonsnummer": "999999999",
          "forretningsadresse": {"landkode": "NO", "kommune": "OSLO"}}


def problems(**changes) -> str:
    """Every error for ROW with the changes applied. None removes a field."""
    record = {key: value for key, value in {**ROW, **changes}.items() if value is not None}
    found = validate.schema_errors(record, validate.SCHEMA, "row")
    return "\n".join(found or validate.row_problems(record, TODAY)[0])


def refresh(entity: dict, branches: tuple = (), options: tuple = (), **changes) -> tuple[dict, str]:
    """Run a registry refresh on ROW against made-up registry answers."""
    def fetch(url: str) -> str:
        return json.dumps({"_embedded": {"underenheter": branches}} if "underenheter" in url else entity)

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "example.json"
        path.write_text(json.dumps({**ROW, **changes}), encoding="utf-8")
        out = io.StringIO()
        argv = ["enrich_brreg.py", "refresh", "--id", "example", "--write", "--checked", "2026-02-02", *options]
        with mock.patch.object(enrich_brreg, "COMPANY_DIR", Path(folder)), \
                mock.patch.object(enrich_brreg, "_fetch", fetch), \
                mock.patch.object(sys, "argv", argv), contextlib.redirect_stdout(out):
            enrich_brreg.main()
        return json.loads(path.read_text(encoding="utf-8")), out.getvalue()


class Order(unittest.TestCase):
    def test_norwegian_location_then_name_and_never_size(self):
        rows = [
            {**ROW, "name": "A abroad", "category": "norwegian", "office_in_norway": False},
            {**ROW, "name": "A group", "category": "international"},
            {**ROW, "name": "A nordic", "category": "nordic"},
            {**ROW, "name": "b large", "brreg_employees": 9000},
            {**ROW, "name": "A small", "brreg_employees": 1},
        ]
        self.assertEqual([r["name"] for r in sorted(rows, key=build.rank_key)],
                         ["A small", "b large", "A nordic", "A group", "A abroad"])


class Validate(unittest.TestCase):
    def test_sound_row_passes(self):
        self.assertEqual(problems(), "")

    def test_schema_rules(self):
        self.assertIn("unknown field", problems(security_staff=12))
        self.assertIn("missing services", problems(services=None))
        self.assertIn("not an allowed value", problems(services=["hacking"]))
        self.assertIn("invalid calendar date", problems(last_verified="2026-02-30"))
        self.assertIn("em dash", problems(notes="A dash \u2014 here"))

    def test_facts_need_support(self):
        self.assertIn("no services", problems(services=[]))
        self.assertIn("office_cities is empty", problems(office_cities=None))
        self.assertIn("employees_source", problems(employees_total=5, employees_as_of="2026-01-01"))
        self.assertIn("delivery_source", problems(delivery="in-house"))

    def test_deleted_entity_cannot_be_verified_or_an_office(self):
        self.assertIn("entity is deleted", problems(registry_deleted_on="2025-12-03"))

    def test_acquirer_history_is_rejected(self):
        self.assertIn("acquirer's history", problems(org_nr_is_acquirer=True, founded="2000-01-01"))

    def test_testing_companies_belong_in_the_pentest_list(self):
        self.assertIn("pentest_list", problems(pentest_list=None))
        self.assertIn("explain why", problems(services=["soc"]))


class Refresh(unittest.TestCase):
    def test_deleted_and_bankrupt_entities_are_reported(self):
        row, out = refresh({"navn": "EXAMPLE AS", "slettedato": "2025-12-03"})
        self.assertIn("DELETED", out)
        self.assertEqual(row["registry_deleted_on"], "2025-12-03")
        self.assertIn("BANKRUPT", refresh({**ENTITY, "konkurs": True})[1])

    def test_a_recorded_deletion_is_not_reported_again(self):
        entity = {"navn": "EXAMPLE AS", "slettedato": "2025-12-03"}
        self.assertNotIn("ALERT", refresh(entity, registry_deleted_on="2025-12-03")[1])

    def test_scheduled_run_touches_only_changed_rows(self):
        self.assertEqual(refresh(ENTITY, options=("--only-changed",))[0], ROW)
        row, _ = refresh({**ENTITY, "navn": "NEW NAME AS"}, options=("--only-changed",))
        self.assertEqual(row["legal_name"], "NEW NAME AS")

    def test_withdrawn_headcount_is_removed(self):
        row, _ = refresh(ENTITY, brreg_employees=17, brreg_employees_as_of="2025-01-01")
        self.assertNotIn("brreg_employees", row)
        self.assertNotIn("brreg_employees_as_of", row)

    def test_acquirer_history_is_not_written(self):
        entity = {**ENTITY, "stiftelsesdato": "1999-01-01", "historiskeNavn": [{"navn": "OLD AS"}]}
        row, _ = refresh(entity, org_nr_is_acquirer=True)
        self.assertNotIn("founded", row)
        self.assertNotIn("former_names", row)

    def test_locations_are_the_main_office_then_active_workplaces(self):
        def branch(city: str, **extra) -> dict:
            return {"beliggenhetsadresse": {"landkode": "NO", "kommune": city}, **extra}

        row, _ = refresh(ENTITY, (branch("TROMSØ"), branch("BERGEN"), branch("OSLO"),
                                  branch("MOSS", nedleggelsesdato="2020-01-01")))
        self.assertEqual(row["office_cities"], ["Oslo", "Bergen", "Tromsø"])

    def test_unchanged_row_dates_the_registry_source_only(self):
        row, _ = refresh(ENTITY)
        self.assertEqual([s["checked"] for s in row["sources"]], ["2026-01-01", "2026-02-02"])
        self.assertEqual(row["last_verified"], "2026-01-01")


class LinkCheck(unittest.TestCase):
    def test_no_answer_is_a_warning_but_a_dead_link_is_broken(self):
        def status(error: Exception) -> str:
            with mock.patch.object(linkcheck.urllib.request, "urlopen", side_effect=error):
                return linkcheck.probe("https://example.no")[1]

        failure = linkcheck.urllib.error.URLError
        self.assertEqual(status(failure(TimeoutError("timed out"))), "warning")
        self.assertEqual(status(failure(OSError(errno.ENETUNREACH, "unreachable"))), "warning")
        self.assertEqual(status(failure(ConnectionRefusedError())), "broken")
        self.assertEqual(status(failure(socket.gaierror(-2, "Name or service not known"))), "broken")
        self.assertEqual(status(linkcheck.urllib.error.HTTPError("", 404, "", {}, None)), "broken")

    def test_unreachable_links_get_a_second_attempt(self):
        failed, gone = ("broken", "connection failed: x"), ("broken", "HTTP 404")
        answers = {"up": [failed, ("ok", "HTTP 200")], "down": [failed, failed], "gone": [gone]}
        with mock.patch.object(linkcheck, "probe", lambda url: (url, *answers[url].pop(0))), \
                mock.patch.object(linkcheck.time, "sleep"):
            results = linkcheck.probe_all(["up", "down", "gone"])
        self.assertEqual([status for _, status, _ in results], ["ok", "broken", "broken"])


class Output(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records = build.load_companies()
        cls.files = {path.relative_to(ROOT).as_posix(): text
                     for path, text in build.outputs(cls.records, TODAY).items()}
        cls.page = cls.files["site/index.html"]

    def test_every_company_is_published_once(self):
        for record in self.records:
            self.assertEqual(self.page.count(f'<tr class="data-row" id="{record["id"]}"'), 1)
        self.assertEqual(self.files["README.md"].count("\n| **"), len(self.records))

    def test_shared_companies_link_to_each_other(self):
        for record in self.records:
            shared = record.get("pentest_list", False) and "pentest_only_reason" not in record
            self.assertEqual(f'href="{build.SIBLING_URL}#{record["id"]}"' in self.page, shared, record["id"])

    def test_structured_data_covers_every_company(self):
        text = re.search(r'<script type="application/ld\+json">(.*?)</script>', self.page, re.S)[1]
        dataset, items = json.loads(text)["@graph"]
        self.assertEqual(dataset["url"], build.SITE_URL)
        self.assertEqual(items["numberOfItems"], len(self.records))

    def test_search_snippet_fits(self):
        self.assertLessEqual(len(re.search(r"<title>(.*?)</title>", self.page)[1]), 70)
        self.assertLessEqual(len(re.search(r'name="description" content="(.*?)"', self.page)[1]), 160)

    def test_no_em_dashes(self):
        for name, text in self.files.items():
            self.assertNotIn("\u2014", text, name)

    def test_short_service_list_has_no_counter(self):
        self.assertEqual(build.shorten(["a", "b"], 4), (["a", "b"], 0))
        self.assertEqual(build.shorten(list("abcde"), 4), (list("abcd"), 1))

    def test_text_is_escaped(self):
        record = {**copy.deepcopy(ROW), "name": "A & <b>", "notes": "<script>"}
        row = build.site_row(record, TODAY)
        self.assertIn("A &amp; &lt;b&gt;", row)
        self.assertNotIn("<script>", row)


class Consistency(unittest.TestCase):
    def test_services_match_the_schema_labels_and_form(self):
        allowed = validate.SCHEMA["properties"]["services"]["items"]["enum"]
        self.assertEqual(sorted(build.SERVICE_LABELS), sorted(allowed))
        form = (ROOT / ".github/ISSUE_TEMPLATE/add-company.yml").read_text(encoding="utf-8")
        offered = set(re.findall(r"[a-z0-9-]+", form[form.index("id: services"):form.index("id: specialty")]))
        self.assertEqual(set(allowed) - offered, set())

    def test_tooling_needs_only_the_standard_library(self):
        paths = list((ROOT / "scripts").glob("*.py"))
        known = sys.stdlib_module_names | {path.stem for path in paths}
        for path in paths:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                names = ([alias.name for alias in node.names] if isinstance(node, ast.Import)
                         else [node.module] if isinstance(node, ast.ImportFrom) else [])
                self.assertEqual({name.split(".")[0] for name in names} - known, set(), path.name)


if __name__ == "__main__":
    unittest.main()
