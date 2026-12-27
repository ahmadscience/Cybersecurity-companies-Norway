# Methodology

These rules apply to both directories:

- [Cybersecurity companies in Norway](https://github.com/ahmadscience/Cybersecurity-companies-Norway): the full list.
- [Penetration testing companies in Norway](https://github.com/ahmadscience/Pentest-companies-Norway): the part of it that is about security testing.

This file, the schema and the tooling are identical in both repositories. A company in both lists has
the same record in both. The full list is edited first, and a check in the pentest repository fails
when the two differ.

## Who is listed

A company needs all of these for a `verified` row:

1. **It sells security work to customers in Norway**, or security software where security is the
   product.
2. **Its own pages describe the service.** For the pentest list that means penetration testing, red
   teaming or a closely related security test.
3. **Its Norwegian presence has been checked** in
   [Enhetsregisteret](https://data.brreg.no/enhetsregisteret/api/docs/index.html), the Norwegian
   register of legal entities.

Resellers of licences and hardware, public authorities and sector CERTs are out of scope.

The pentest list also keeps companies from its 2023 and 2025 editions where no current penetration
testing page was found. The notes on those rows say so, and the service is not listed. A few rows are
only in the pentest list, for example because the company has closed. `pentest_only_reason` gives the
reason.

## Order

1. Companies with a registered entity or a published address in Norway.
2. Among those: Norwegian companies, then Nordic groups, then international groups.
3. A to Z.

Companies with no Norwegian entity come last, also A to Z. Size, sponsorship and the maintainer's
employer have no effect. The order says nothing about quality.

## What each field means

### Location in Norway

`office_in_norway` is true when the company has an active entity in Enhetsregisteret with a Norwegian
address, or publishes a Norwegian address itself. False means that no such entity was found. The
company may still have customers or staff in Norway.

`office_cities` lists municipalities: the registered address first, then every municipality where the
entity has an active workplace in the register. This covers the whole company. It does not show where
the security team works, so ask.

### Category

Where the group that controls the company has its headquarters:

| Value | Meaning |
| --- | --- |
| `norwegian` | Norway, including locally owned member firms of international networks |
| `nordic` | Denmark, Finland, Iceland or Sweden |
| `international` | Anywhere else |

### Services

Only services the company describes on its own pages. An empty list means none could be confirmed, and
the notes explain why. The allowed values are in [`data/schema.json`](../data/schema.json).

### Delivery

Who does the work: `in-house`, `mixed` or `partner-network`. It needs a source. The field is left out
or set to `unknown` when this could not be established.

### Employees

The whole company, never the security team. There are two sources:

| Label | Field | Source |
| --- | --- | --- |
| company | `employees_total` | The company's own statement, with link and date |
| registry | `brreg_employees` | Filed with Enhetsregisteret for that legal entity |

The company's number is shown when there is one. The two can differ, because one may cover a group and
the other a single entity. The size of the security team is not recorded: almost no company publishes
it, and estimates could not be checked.

### Org. no.

The nine-digit number of the Norwegian entity behind the service. Name search in the register is
imprecise, so a person confirms each number once. If the number belongs to a company that acquired the
listed one, `org_nr_is_acquirer` is set and the acquirer's history is left out.

### Verification and date

| Value | Meaning |
| --- | --- |
| `verified` | Entity and at least one service confirmed from a primary source |
| `partial` | Something is still open, and the notes say what |
| `unverified` | The company or its security service could not be confirmed |

`last_verified` is the date the row was last reviewed. The build warns after 12 months and fails after
24. Each source also has its own date.

## How facts are collected

- `enrich_brreg.py` reads names, addresses, workplaces and headcount from Enhetsregisteret and reports
  deleted, bankrupt or closing entities. It runs on a schedule and proposes changes for a person to
  review. Nothing is published without that review.
- `fetch_signals.py` finds relevant sentences on company pages. It never writes data.
- `validate.py` checks every record against the schema and the rules above.
- `linkcheck.py` tests every source link each week.

AI-assisted tools were used in the 2026 editions to collect and compare public sources. Those rows say
so in `verified_by`. The 2023 and 2025 lists were compiled by hand. Mistakes can remain, so follow the
sources before you rely on a row.

## Corrections and removal

- Anyone can correct a fact with a public source.
- A company can correct its own row. Its statement is recorded as its own.
- When sources disagree, the notes say so.
- A company can ask to be removed, or to have one fact removed, without giving a reason. The changelog
  records that a removal happened, not who asked. Git history keeps the old version.

Nobody can pay to be listed, moved or removed. The maintainer, Ahmad Abdur Rehman, works at Experis,
which is listed under the same rules.
