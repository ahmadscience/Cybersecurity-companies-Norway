# Credits

## Author and originator

**Ahmad Abdur Rehman** ([ahmad.science](https://ahmad.science/), [LinkedIn](https://www.linkedin.com/in/ahmadscience/))

The list was started in 2023 and maintained by the author through three editions:

| Edition | Date | Scope |
|---|---|---|
| [39 pentest firms in Norway](https://ahmad.science/2023/02/24/33-pentest-firma-i-norge-sikkerhetstesting-inntrengingstesting/) | February 2023 | The original list, 39 companies, with a short description of each. |
| [50+ security testing companies in Norway](https://ahmad.science/2025/05/06/50-selskaper-som-tilbyr-sikkerhetstesting-pentest-i-norge-2025-utgaven/) | May 2025 | Expanded past 50 companies, split into Norwegian and international providers. |
| [Pentest-companies-Norway](https://github.com/ahmadscience/Pentest-companies-Norway) | 2026 | The 2025 list turned into an open, verifiable dataset with a source behind every claim. |
| This repository | 2026 | The dataset widened from penetration testing to cybersecurity and information security, with capability tags, delivery models and confirmed in-house staff counts. |

The importance of that lineage is simple: the hard part was knowing which companies to look at.
Verifying them is comparatively mechanical, and that is what this repository adds.

### What the maintainer vouches for

The maintainer works at Experis and attested to 40 or more security practitioners across its
security disciplines. Digital Trust’s founder reported four or more people across the company.
Neither is an independently verified, current Norway-only practitioner count. The dates and
sources are in the respective company files. See the [provider review](docs/provider-review-2026-12-14.md).

Registry totals cover the whole legal entity. See the [rules for estimates](docs/methodology.md#guarded-estimates).

If you reuse this dataset, the licence requires that you credit the author and link back here:

> Started in 2023 by Ahmad Abdur Rehman (https://ahmad.science/) as a list of penetration testing
> companies in Norway, widened in 2026 to cybersecurity and information security companies.
> Source: https://github.com/ahmadscience/Cybersecurity-companies-Norway

## Hiring or connecting

The author is on [LinkedIn](https://www.linkedin.com/in/ahmadscience/) and writes at
[ahmad.science](https://ahmad.science/). Hiring security people, or scoping security work of your own,
is the usual reason people get in touch.

## Contributors

Thank you to everyone who adds a company, corrects a figure or reports a dead link. Corrections with
sources are the most valuable contribution there is.

<!-- New contributors are added here as their pull requests are merged. -->

- Ahmad Abdur Rehman ([@ahmadscience](https://github.com/ahmadscience)): dataset, verification, tooling

## Data sources

This project stands on open data and on companies publishing facts about themselves:

- **[Enhetsregisteret](https://data.brreg.no/enhetsregisteret/api/docs/index.html)**: the Norwegian
  Central Coordinating Register for Legal Entities, operated by the Brønnøysund Register Centre.
  Company registrations, headcounts, addresses and rename histories come from here. Open, free, no
  API key. It never tells us what anyone does, so it is never used as a security staff count.
- **Company websites**: headcounts, services, capability claims and certifications that companies
  publish themselves.
- **News coverage**: used to date acquisitions and name changes, and cited per row.
- **People who know the market**: attestations, named per row, and always weaker on paper than a
  published figure.

## Licensing

- Dataset: [CC BY 4.0](LICENSE), reuse freely, including commercially, with attribution.
- Code: [MIT](LICENSE-CODE).
