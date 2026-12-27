# Contributing

The quickest way is an [issue form](../../issues/new/choose): add a company, correct a listing, dispute
a claim or ask to be removed. Issues are public, so leave out confidential and personal information.

You can also edit the data and open a pull request.

## Which repository?

| The company | Edit first |
| --- | --- |
| Is in the full list, or belongs there | [Cybersecurity-companies-Norway](https://github.com/ahmadscience/Cybersecurity-companies-Norway) |
| Is only in the pentest list (`pentest_only_reason` is set) | [Pentest-companies-Norway](https://github.com/ahmadscience/Pentest-companies-Norway) |

A company that offers penetration testing or red teaming gets `"pentest_list": true` and appears in
both. After changing it in the full list, run this in the pentest repository to copy the change:

```bash
python3 scripts/check_sibling.py ../Cybersecurity-companies-Norway --write
python3 scripts/build.py
```

## Rules

1. Every fact needs a public source.
2. Leave out what you cannot confirm, and say so in `notes`.
3. List a service only if the company describes it on its own pages.
4. `employees_total` covers the whole company. Security team sizes are not recorded.
5. Write plain, factual English. No marketing, no rankings and no em dashes.
6. Say so if you work for, with or against the company.

The [methodology](docs/methodology.md) defines each field.

## Add a company by hand

Create `data/companies/<id>.json`, where the file name matches `id`:

```json
{
  "id": "example-company",
  "name": "Example Company",
  "legal_name": "EXAMPLE COMPANY AS",
  "website": "https://example.no",
  "category": "norwegian",
  "org_nr": "999999999",
  "office_in_norway": true,
  "office_cities": ["Oslo"],
  "specialty": "One factual line on what the company does.",
  "services": ["penetration-testing", "incident-response"],
  "pentest_list": true,
  "verification": "partial",
  "last_verified": "2026-12-27",
  "verified_by": "@your-handle",
  "sources": [
    { "url": "https://example.no/om-oss", "type": "company-site", "checked": "2026-12-27" }
  ]
}
```

To find the org. number, list the registry's candidates and check the match yourself. The search is
imprecise and often returns unrelated companies.

```bash
python3 scripts/enrich_brreg.py propose --id example-company
python3 scripts/enrich_brreg.py refresh --id example-company --write   # after adding org_nr
```

## Before you open the pull request

The tools need Python 3.10 or newer and nothing else.

```bash
python3 scripts/validate.py
python3 -m unittest discover -s tests
python3 scripts/build.py        # then commit the generated files
```

Do not edit `README.md`, `site/index.html` or `export/` by hand.

Please follow the [code of conduct](CODE_OF_CONDUCT.md).
