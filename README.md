# OpenDocs Europe Index

**Which document formats do EU government websites link to?**

This project sampled pages from 999 government websites across the 27 EU member states and counted the office documents they link to:

- **ODF**: the open format (`.odt`, `.ods`, `.odp`)
- **OOXML**: modern Microsoft Office (`.docx`, `.xlsx`, `.pptx`)
- **Legacy Microsoft**: older Office formats (`.doc`, `.xls`, `.ppt`)
- **PDF**: reported separately, never mixed into the office-document shares

It then sets each country's result next to that country's own stated policy on open document formats.

![ODF share by country](outputs/chart_country_ranking.png)

---

## Key results

Crawl of 10–11 December 2026, up to 100 pages per site.

| | Result |
|---|---|
| Sites that link to **any** ODF file | **32 of 817** sites with document links (3.9%) |
| ODF share of editable office documents, average site | **1.7%** (OOXML 72%, legacy Microsoft 26%; 477 sites) |
| PDF share of all document links, average site | **85%** |
| Countries where no ODF link was seen in the sample | **12 of 27** |

Of the 32 sites with ODF links, 30 served the ODF content type and 28 are confirmed by their file contents. ODF tends to appear where one team chose it, such as a Slovak ministry, a Spanish city or the French Ministry of Justice, rather than across a whole country's government.

Which formats the editable documents use, by country:

![ODF, OOXML and legacy Microsoft shares by country](outputs/chart_format_mix.png)

ODF share next to each country's own policy (descriptive only):

![ODF share grouped by national policy level](outputs/chart_policy.png)

The full list of findings and caveats is in **[FINDINGS.md](FINDINGS.md)**. How every number was produced is in **[METHOD.md](METHOD.md)**.

---

## How it works

1. **Build the site list** from Wikidata: 37 government websites per country.
2. **Read robots.txt and sitemaps**, then draw a seeded random sample of pages. Sites without a usable sitemap are crawled from the homepage.
3. **Fetch the pages** through ScrapeOps, moving to a country-specific or residential route only when a request fails.
4. **Classify every document link** by its file extension.
5. **Verify** all ODF links, plus samples of the other formats, by content type and file bytes.

**robots.txt.** Python's built-in parser uses the first matching rule. The RFC 9309 standard uses the longest one, so this project has its own matcher:

<img src="docs/screenshots/robots-txt.png" width="720" alt="Terminal: the built-in parser blocks an allowed section that the RFC 9309 matcher permits">

**Classifying links.** Some links, such as those on gov.pl, have no extension and are counted as unknown. The gov.pl link below is real; the others are made-up examples:

<img src="docs/screenshots/classify-links.png" width="720" alt="Terminal: example links classified as ODF, legacy, OOXML, unknown or not a document">

**Checking file bytes.** An extension is only a claim, so the check reads the start of each file. These are small sample files made for the demo:

<img src="docs/screenshots/file-bytes.png" width="720" alt="Terminal: sample files identified as ODF, other zip, OOXML, legacy or HTML from their bytes">

---

## Using the data (no setup needed)

All results are plain CSV files and PNG charts in [`outputs/`](outputs). You can open them in Excel, LibreOffice, Google Sheets or pandas.

| File | What it contains |
|---|---|
| `country_ranking.csv` | One row per country: ODF / OOXML / legacy / PDF shares, site counts, confidence flags |
| `country_vs_policy.csv` | The same, joined with each country's policy level and source |
| `site_metrics.csv` | One row per website: link counts by format, shares, crawl status, `in_scope` flag |
| `odf_sites.csv` | The 32 sites that link to ODF, each with a sample link you can open |
| `handcheck_stratified.csv` | Verification of all 147 ODF links plus samples of 50 OOXML and 50 legacy links |
| `handcheck_100.csv`, `anchor_check.csv` | Earlier quality checks on random links |
| `sensitivity_headline.csv`, `dedup_sensitivity.csv` | Headline numbers under alternative rules (out-of-scope sites removed, shared URLs counted once) |
| `route_needs_by_country.csv`, `route_test_30.csv` | Which sites needed a country-specific proxy route during the crawl |
| `homepage_hosts.csv` | Side finding: third-party hosts loaded by government homepages |
| `chart_*.png` | The four charts |

Inputs are in [`data/`](data): `sites.csv` (the 999 websites), `policy.csv` (each country's policy, with sources), and supporting lists.

To print the top ten countries (needs pandas), run `python scripts/show_results.py`:

<img src="docs/screenshots/results.png" width="720" alt="Terminal: top ten countries by ODF share, with pooled share, site counts and low-confidence flags">

### How to read the numbers

- **Editable** means ODF + OOXML + legacy Microsoft. PDF is never part of that denominator.
- **Site mean:** each site's share is computed first, then those shares are averaged within each country, so a big portal does not outweigh a small town hall. Pooled (all-links) shares are given as a secondary view.
- **"No ODF seen"** means none appeared on the sampled pages. It does not mean the site has none.
- **Low confidence:** countries with fewer than 15 sites with editable links are flagged.
- **No causal claims:** the policy comparison is descriptive only.

---

## Reproducing the crawl

You only need this to re-run the data collection. The analysis results are already in `outputs/`.

### Requirements

- Python 3.12
- A [ScrapeOps](https://scrapeops.io) account. The crawl uses its Proxy API and costs credits.

### Setup

```bash
git clone https://github.com/inoion/Opendocs-Europe-Index.git
cd Opendocs-Europe-Index
pip install -r requirements.txt
cp .env.example .env
```

<img src="docs/screenshots/setup.png" width="640" alt="Terminal: clone the repository, install the requirements and create the .env file">

Then open `.env` and fill in:

| Variable | Meaning |
|---|---|
| `SCRAPEOPS_API_KEY` | Your ScrapeOps API key. It is read from `.env` only and is never printed or logged. |
| `CONCURRENCY` | Maximum parallel requests (match your ScrapeOps plan) |
| `MAX_CREDITS` | Hard spending limit: the crawler stops when its running estimate reaches this |

`.env` is git-ignored. Never commit it.

### Pipeline

Run the steps in order from the project folder. Every step can be restarted: finished sites and fetched pages are skipped.

| # | Step | Command | Output |
|---|---|---|---|
| 1 | Check the API key | `python -m src.probe` | console |
| 2 | Build the site list | `python -m src.build_sites` | `data/sites.csv` |
| 3 | Pilot crawl (optional) | `python -m src.crawler --pilot`<br>`python -m src.pilot_report` | console |
| 4 | Full crawl | `python -m src.crawler --all --site-conc 150` | `data/opendocs.duckdb` |
| 5 | Retry failed sites | `python -m src.crawler --all --retry-failed` | same database |
| 6 | Homepage hosts | `python -m src.homepage static`<br>`python -m src.homepage render --n 100` | `homepage_hosts` table |
| 7 | Link checks | `python -m src.verify unknown`<br>`python -m src.verify hand`<br>`python -m src.verify anchor` | `outputs/handcheck_100.csv`, `outputs/anchor_check.csv` |
| 8 | Stratified ODF check | `python -m src.verify_stratified links`<br>`python -m src.verify_stratified routes` | `outputs/handcheck_stratified.csv`, `outputs/odf_sites.csv`, `outputs/route_test_30.csv` |
| 9 | Analysis and charts | `python -m src.analysis` | `outputs/*.csv`, `outputs/*.png` |
| 10 | Sensitivity views | `python -m src.sensitivity` | `outputs/sensitivity_headline.csv`, `outputs/dedup_sensitivity.csv` |

`data/policy.csv` is researched by hand and is not generated by any step. The database, raw HTML (`data/raw/`), logs and account usage files are created locally and are not in the repository.

### See what the crawl did

These two scripts read the local database, so they only work after you have run your own crawl.

Request outcomes by route (`python scripts/fetch_log.py`). ScrapeOps retries internally, so this does not show how often the sites themselves blocked a request:

<img src="docs/screenshots/request-log.png" width="720" alt="Terminal: request counts by proxy route and status, and network errors by type">

Why each site's crawl stopped (`python scripts/stop_reasons.py`):

<img src="docs/screenshots/stop-reasons.png" width="720" alt="Terminal: number of sites per stop reason, and how pages were discovered">

These terminal images are drawn from real captured output. Local file paths were removed from the setup image.

---

## Project layout

```
src/
  fetcher.py            ScrapeOps requests: basic → country route → residential, retries, credit limit
  crawler.py            robots.txt, sitemaps, seeded random page sample, breadth-first fallback
  robots.py             robots.txt parser (RFC 9309)
  classify.py           link extraction and format classification by file extension
  build_sites.py        builds the 999-site list from Wikidata
  homepage.py           third-party hosts on homepages (static and JS-rendered)
  verify.py             header checks on random samples of links
  verify_stratified.py  verification of every ODF link plus OOXML/legacy samples
  analysis.py           site and country metrics, CSV exports
  sensitivity.py        headline under alternative rules
  charts.py             PNG charts
data/                   inputs: site list, policy table, check results
outputs/                results: CSVs and charts
scripts/                small helpers that produce the terminal output shown above
docs/screenshots/       images used in this README
METHOD.md               full method, quality checks, limits and unverified items
FINDINGS.md             findings, headline numbers and caveats
```

---

## Limitations

- These figures describe links on **sampled public web pages** only. They say nothing about documents used internally or not linked from those pages.
- 67 of the 999 sites returned no pages: 45 because robots.txt did not allow it or could not be reached, and 22 because requests failed or were blocked. Another 115 showed no document links.
- Policy levels for 18 countries were not checked. Several policy notes are marked unverified.
- All unverified items are listed in [METHOD.md](METHOD.md).
