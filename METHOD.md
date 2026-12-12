# Method: OpenDocs Europe Index

Status: final for the run of 10–11 Dec 2026 (data frozen 11 Dec 2026).

## Question

Of the editable office documents (not PDFs) linked from EU government websites, how many are ODF (.odt/.ods/.odp), Microsoft OOXML (.docx/.xlsx/.pptx), or legacy Microsoft (.doc/.xls/.ppt)? How does this compare with each country's stated open-standards policy?

## 1. Site list (`data/sites.csv`)

- **No single official EU list of government websites exists.** The list is assembled from Wikidata, property P856 ("official website"), queried on 2026-12-10. Raw query results are cached in `data/wikidata_cache/` so the list is reproducible.
- Target 37 sites per EU-27 country in three tiers:
  - **national (15)**: items whose type is a subclass of *ministry* (Q192350) or within two subclass levels of *government agency* (Q327333), with country = the member state, not dissolved, and no population (which excludes settlements). Embassies (Q3917681 subclasses) are excluded. Ministries come first, then other national bodies ranked by Wikidata sitelink count (a notability proxy).
  - **regional (10)**: current first-level divisions listed on the country item (P150, no end date). Where fewer than 10 have websites, second-level divisions fill the gap (LU and MT have no regional government, so municipalities or local councils fill this tier).
  - **city (12)**: items of a city or municipality type (subclasses of Q515, Q15284, Q1549591, Q5119) with population > 10,000, largest first.
  - Shortfalls in one tier are topped up from spare rows in other tiers. Every country reached 37.
- Normalisation: lowercase host, registrable domain via the Public Suffix List (tldextract's bundled snapshot), plus the exact homepage URL. De-duplicated by host plus up to two path segments, so sub-sites on a shared host (e.g. `www.gov.pl/web/finanse`) stay distinct. Language and landing segments (`/en/`, `/index.html`) are ignored. Social media, Wikipedia, `europa.eu` and foreign ccTLDs are dropped.
- Dead domains: no DNS answer (A/AAAA) on 2026-12-10 → dropped and logged in `data/sites_dropped_dns.csv` (51 rows).
- `source` = `wikidata:<QID>:P856` and `source_url` = the Wikidata item, so every row can be traced.
- **Not used**: Eurostat GISCO/LAU lists and national agency directories (e.g. bund.de). City ranking uses Wikidata population (P1082), which is not checked against Eurostat. *Unverified.*
- Known noise from Wikidata typing, kept as-is: some non-ministerial bodies appear in "national" (central banks, national libraries, courts, and one Irish cathedral tagged as a government body); a German Land ministry appears in DE "national". Tier labels are descriptive and not used to weight metrics.
- Swedish county administrative boards (`lst.se`, SE0979–SE0987): their homepages load, but almost every linked page returns HTTP 404 on every route we tried (basic, geo SE, residential SE, a direct request with a different user agent, and a JS-rendered request: 10 diagnostic requests). They are reported as failures (`blocked`, >70% of the first 20 page requests failed), not as zero ODF. Our reading is that the Wikidata website URLs for these boards are out of date. *Unverified.* We did not replace them by hand.
- For the three smallest countries (CY, LU, MT) the national query timed out on Wikidata. The same type filter was applied locally to all of the country's items that have a website (`*_national_fb.json`).

## 2. Policy (`data/policy.csv`)

Desk review on 2026-12-10. Each row cites a source URL. Levels:

- **mandate**: BE (federal departments only, 2006 Council of Ministers decision; implementation status unverified), PT (Law 36/2011 and RNID; current RNID table unverified).
- **comply-or-explain**: NL (Forum Standaardisatie "pas toe of leg uit" list; not an absolute mandate; the cited source is the 2009 list and the 2026 listing is unverified). Coded `mandate` before the 12 Dec review.
- **target**: DE. Reported inconsistently: the Deutschland-Stack (IT-Planungsrat B-2026/03, 18 Mar 2026) lists ODF + PDF/UA as the only document formats, while the EU Open Source Observatory reports a 2027 standardisation target, and press reports say 2028. Coded `target` because the deadline has not passed.
- **recommendation**: FR (RGI v2, 2016: ODF recommended, OOXML not recommended).
- **both allowed, neither required**: SK (Decree 78/2020), PL (KRI 2024), IT (AgID Allegato 2, 2024), DK (B103, ODF *or* OOXML). Coded on analyst review on 12 Dec 2026, with the source in `policy.csv`; the source texts were not re-read in this project (*unverified*).
- **not checked** (was `unclear` before the 12 Dec review): all others, including ES and CZ (national format catalogue not read) and every row where the desk review found no ODF-specific rule. It means the policy was not established in this review. **It does not mean no policy exists.**
- We never describe ODF as "the format the EU recommends"; we cite each country's own text.

## 3. Fetching

- ScrapeOps Proxy API. Route ladder: **basic** (no country) → **geo** (`country=<cc>`) → **residential** in-country (`residential-proxy.scrapeops.io:8181`, username `scrapeops.country=<cc>`). **LU starts on residential** (the geo route exited in the US). A site that needed a higher route keeps using it for its remaining pages.
- Retries: only on a timeout, connection error, ScrapeOps 500 (its internal retries already failed) or a block (401/403/407/408/425/429/451/502/503/504/52x). A timeout or connection error is retried once on the same route; then the route is escalated once. A 500 or block escalates at once. 404 and every other target answer are never retried. ScrapeOps 429 (our concurrency over the plan) backs off on the same route, up to 3 times (not billed).
- `--direct-first` (a plain request from the analyst's machine before ScrapeOps, logged as route `direct`) exists but was **not used**.
- **Verified by probe on 2026-12-10**: the docs list 12 geo countries (EU: fr, de, it, es), but `country=` on the standard API gave in-country exits for 25 of 27 EU codes (checked against api.country.is). LU fell back to a US exit, and one FR call exited in the US while another exited in FR. We do not verify the exit country of each crawl request: *a "geo" fetch is not guaranteed to be in-country.* Residential exits were confirmed for PL and AT.
- **Credits**: the project keeps a running, conservative per-request estimate in `fetches.credits`, and `MAX_CREDITS` in `.env` is a hard stop. Usage totals are deliberately not reported here; they are being checked against the ScrapeOps dashboard.
- Per-site cap: 250 credits.
- **"Needed the next route"** (`needed_geo`, `needed_residential` in `site_metrics`; `outputs/route_needs_by_country.csv`) means the site's plain request failed (timeout, block or error) and a page then loaded on the next route. It does **not** show that the site geo-blocks. 199 of 999 sites needed the geo route; 43 needed residential, of which 37 are LU sites that start on residential by design, so 6 sites outside that design. A re-test on 12 Dec of 30 seeded homepages from the 199, fetched once on each route without escalation: basic 29/30, geo 29/30 (the same site, CY0175, failed both). (`outputs/route_test_30.csv`). No claim is made about geo-blocking.
- Concurrency: global cap from `CONCURRENCY` (200 until 11 Dec 12:40, then 150 because the account was shared with another project), 3 concurrent requests per host, 125 s timeout (ScrapeOps retries internally for up to 2 min). One retry on timeout before escalating; back off on 429.
- Every attempt is logged in `fetches` (URL, UTC time, route, country, status, bytes, error). HTML bodies are stored gzipped in `data/raw/<site_id>/`. Documents are never downloaded.

## 4. Crawl and sampling

1. `robots.txt` is parsed per RFC 9309 (`src/robots.py`: the longest matching rule wins, Allow wins ties, `*` and `$` wildcards; agent token `OpenDocsEuropeIndex`, so `*` groups apply). The pilot used Python's `urllib.robotparser`, which applies the first matching rule in file order and wrongly blocked whole sites whose robots.txt reads `Disallow: /` followed by `Allow: /<section>/`; it was replaced before the full crawl. A 4xx (except 401/403/429) counts as "allow all". A 401/403/429/5xx or timeout is retried up to 3 times with backoff, the last time on a higher route; if it still fails, the site is treated as **disallow all** and listed in `data/robots_unreachable.csv` (21 sites). Disallowed URLs are skipped and counted per site (`robots_skipped`); sites whose robots.txt disallows every sampled URL are reported as `zero_pages_robots` (45 sites, including the 21 with an unreachable robots.txt).
2. Sitemaps come from `Sitemap:` lines, else `/sitemap.xml` then `/sitemap_index.xml`. Indexes and `.xml.gz` files are expanded. At most 10 sitemap documents are fetched per site (30 in the pilot), nested at most 3 deep; when an index has more children, a seeded random subset is taken.
3. **Sampling**: a draw of up to 200 page URLs, stratified across leaf sitemaps in proportion to their size (at least 1 each), at random, then put in a fixed random order. Seed per site = SHA-256(`20261210:<site_id>`); stored in `site_status.seed`.
4. **Adaptive stopping**: pages are fetched in that order in batches of 25, so a site's pages are always a prefix of its draw. A site stops when (a) it has ≥30 editable document links and its ODF share moved by less than 5 points over the last batch (`converged`), or (b) it reaches **100 pages** (`page_cap_100`), or (c) it has 100 pages with no document link of any kind, or (d) it reaches 250 credits, or (e) more than 70% of its first 20 page requests failed (`blocked`). The reason is stored in `site_status.stop_reason`.
5. If no sitemap lists any in-scope page, a breadth-first crawl starts at the homepage, to depth 2, under the same stopping rules. If a sitemap is stale (≥10 failed pages, ≥90% of them HTTP 404, under 30% ok), the site falls back to the breadth-first crawl (`sitemap_stale>bfs`). If the homepage redirects to another domain (no in-scope links, and one other registrable domain holds ≥30% and ≥10 of its links), that domain is added to the site's scope and its own robots.txt is honoured (`alias:` in `discovery`).
6. **Scope**: the site's registrable domain. When several sites in the list share a registrable domain (e.g. `*.gov.mt`, `*.gouvernement.lu`), each stays on its own host. When they share a host (e.g. `www.gov.pl/web/<ministry>`), each stays under its own path prefix.
7. Sitemap entries that are files (pdf, docx, …) count as document links with `source=sitemap`.

## 5. Link classification

- Every `<a href>` on a fetched HTML page is resolved against the page URL (respecting `<base href>`). Links to any host count, because a document linked from the page is published by the site even if it is hosted on a CDN.
- The extension is read from the URL path, case-insensitive. If the path is a script (`.php`, `.aspx`, …) or has no extension, the `filename=`, `file=`, `fname=`, `name=` or `f=` query parameter is used.
- ODF = odt, ods, odp · OOXML = docx, xlsx, pptx · legacy = doc, xls, ppt · PDF = pdf · other = csv, rtf, zip, txt, odg, docm, … (counted separately).
- **unknown**: download-like URLs with no extension (`download`, `getfile`, `attachment`, `/files/<n>`, `docid=` …). A seeded sample of up to 100 is checked by HEAD request for content type (§7).
- **Anchor hints** (`anchor_ext`): a file type stated in the anchor's own markup (`download="x.docx"`, `type=` MIME, filename or "Format: pdf" in the link text or aria-label). This was added because gov.pl links documents as `/attachment/<uuid>`. Rule set before the full run: a seeded sample of 100 anchor-hinted links is checked by HEAD request; if ≥95% of the links that answered have a content type matching the declared type, anchor hints are promoted into the primary metric as "extension or declared type"; otherwise they stay a sensitivity column. Outcome: **not promoted.** 100 links drawn from 5,813 anchor-hinted links; 83 answered a HEAD request; 78 matched (94.0%, below the 95% bar). By declared type: OOXML 21/21, legacy 11/11, PDF 46/51 (the 5 misses were links declared PDF that returned an HTML page). The primary metric therefore stays extension-only. Because the anchor-hinted links are few, the `*_anchor` columns differ from the strict ones by at most a few tenths of a point for most countries (largest change: PL, where 12 more sites gain editable links, all non-ODF). Both versions are exported (`*_strict` and `*_anchor` columns).
- Links are de-duplicated by normalised URL (https, lowercase host without `www.`, sorted query, no fragment) within a site.

## 6. Metrics

- Editable = ODF + OOXML + legacy. **PDF is never in the editable denominator.**
- Per site: ODF share = ODF / editable; OOXML and legacy likewise; PDF share = PDF / all known-format document links.
- **A** (per country) = mean of site ODF shares, over sites with ≥1 editable link.
- **B** = share of sites with ≥1 ODF link, among sites with ≥1 document link.
- **C** = mean OOXML and legacy shares (same sites as A); mean PDF share (sites with ≥1 document link).
- Sites are weighted equally within a country. Document-level pooled shares are reported as a secondary view (`doclevel_*`). The chart shows both; countries where they differ by more than 5 points are flagged (`gap_flag`; MT and ES).
- **Small-sample robustness:** 184 of 477 sites have 5 or fewer editable links, so one site with 2 ODF links out of 2 scores 100%. `A_odf_share_min5` is A over sites with at least 5 editable links (`sites_min5` gives the count). Current A is kept as the primary figure.
- `odf_sites` = number of sites in the country with at least one ODF link; `one_site` = the country's ODF share comes from a single site.
- Excluded from shares and counted: sites with zero pages fetched (`zero_pages`) and sites with no document links seen (`no_documents_seen`). **"No documents seen" is not "zero ODF".**
- Countries with fewer than 15 sites with editable links are flagged `low_confidence`.
- **Scope flag.** `site_metrics.in_scope` is false for five sites that are not EU-27 government bodies: Uppsala University (SE0973, uu.se), the International Court of Justice (NL0716, icj-cij.org) and three Northern Cyprus municipalities (CY0175–CY0177). Their rows are kept and the country tables include them. Uppsala alone holds 5.4% of pooled editable links (1,485 of 27,459), so pooled shares move when it is dropped; site means barely move. `outputs/sensitivity_headline.csv`:

| View | Sites with docs | Sites with ODF (B) | Sites with editable | ODF site-mean (A) | OOXML | Legacy | PDF | Pooled ODF / OOXML / legacy |
|---|---|---|---|---|---|---|---|---|
| All 999 | 817 | 32 (3.9%) | 477 | 1.7% | 72.1% | 26.3% | 84.8% | 0.5% / 49.1% / 50.4% |
| 994 in scope | 813 | 32 (3.9%) | 474 | 1.7% | 72.0% | 26.3% | 84.8% | 0.6% / 46.8% / 52.7% |
| All, shared URLs once | 806 | 32 (4.0%) | 469 | 1.7% | 71.6% | 26.7% | 84.8% | 0.5% / 49.0% / 50.5% |
| 994 in scope, shared URLs once | 802 | 32 (4.0%) | 466 | 1.7% | 71.5% | 26.8% | 84.8% | 0.6% / 46.7% / 52.8% |

- **Shared domains.** 222 sites share a registrable domain with another site (gov.mt 31, government.bg 17, gouvernement.lu 16, www.gov.cy 15, kormany.hu 15, www.gov.pl 15, gov.si 14, lrv.lt 11). Crawling was scoped per site (own host, or own path prefix on a shared host), but shared portals still put the same page under more than one site: 411 fetched page URLs appear under 2 or more site_ids (1,555 site-page rows; mostly www.gov.si, ostbelgienlive.be and the gov.mt subdomains), and 39 of them carry document links. `src/sensitivity.py` recomputes the headline with each page given to one site (the site whose homepage URL is the longest prefix of the page, else the lowest site_id) and each document link counted once overall: 538 document-link rows drop out, the ODF count stays 147 and the 32 ODF sites stay 32. A and B change by less than 0.1 point at EU level; the largest country change is SI (A 0.5% → 0.7%). Per-country results are in `outputs/dedup_sensitivity.csv`. The primary figures keep all rows.

## 7. Quality checks

**Coverage.** 999 sites targeted (27 countries × 37); 932 returned pages; 817 showed document links; 477 showed editable links; 67 returned no pages (45 robots.txt, 19 failed, 3 blocked). 77,309 pages fetched OK, 2,420 page requests failed (3.0%). 357,957 document links recorded.

| Site status | Sites |
|---|---|
| usable (≥1 editable link) | 477 |
| documents seen, but no editable ones | 340 |
| no document links seen | 115 |
| zero pages: robots.txt disallows or unreachable | 45 |
| zero pages: every request failed | 19 |
| zero pages: blocked (>70% of first 20 failed) | 3 |

18 sites in all hit the "blocked" rule; 15 of them still had a few pages (mostly the 9 Swedish `lst.se` boards, §1). Stop reasons: page cap 616, BFS exhausted 126, converged 110, robots 45, sample exhausted 44, no documents after 100 pages 13, blocked 18, pilot rules 27.

**Retry pass.** One `--retry-failed` pass re-ran 70 sites with zero pages that were not blocked; 5 recovered (408 pages). Most of the rest still had an unreachable robots.txt and stay `zero_pages_robots`.

**Pilot (30 sites: DE, ES, FR, IT, PL, RO, SE; ≤200 pages).** 5,033 pages OK, 237 failed. It showed the Swedish stale-sitemap problem and the `/attachment/<uuid>` links on gov.pl, which led to the stale-sitemap fallback and the anchor-hint rule.

**Hand check (`outputs/handcheck_100.csv`).** 100 random classified document links, checked by HEAD request: 68 match the assigned format, 4 mismatch, 28 undetermined (no answer, or a generic content type). All 4 mismatches are `.pdf` URLs that now return an HTML page (likely dead links that serve an error page). By group: PDF 65 match / 4 mismatch / 20 undetermined; OOXML 3 / 0 / 1; legacy 0 / 0 / 7. No ODF link fell in the random sample (ODF is 0.04% of document links).

**Stratified check (12 Dec, `outputs/handcheck_stratified.csv`).** The hand check above contained no ODF link and no verified legacy link, so a second check targeted the formats the story rests on: all 147 ODF links (32 sites), plus a seeded 50 OOXML and 50 legacy links balanced across countries (at most 5 per site; 27 and 26 countries). Fetched through ScrapeOps (basic route, geo on failure), not directly, because direct requests from the analyst's machine were refused by several sites. Each response was checked two ways: content type against the extension's group, and the file's first bytes (ODF zip with an `opendocument` mimetype entry, OOXML zip, OLE2 header for legacy).
- **ODF:** 146 of 147 live (1 no answer, Volos, ScrapeOps 500), 0 dead (404/410). 143 of the 146 live links are really ODF (97.9%): content type matches for 143, first bytes for 136 (7 are zip files whose mimetype entry is not first; content type is ODF). 3 return an HTML page: Zadar County (1 of 3), Emilia-Romagna (its only ODF link) and Slovak Ministry of Finance (1 of 15).
- **OOXML:** 49 of 50 live (1 dead); 48 of 49 match (98.0%). The miss is a Budapest API URL returning JSON.
- **Legacy:** 49 of 50 live (1 dead); 47 of 49 match (95.9%). The misses return HTML (Emilia-Romagna, Belgian finance ministry).
- **Per site:** 32 sites link to ODF files; 30 of them served the ODF content type on at least one link; 28 are content-confirmed (the file's first bytes are an ODF package). Not confirmed: Volos (no answer) and Emilia-Romagna (its only ODF link serves HTML) for content type; the two Slovenian ministries (SI0891, SI0902) for content, because their `izvoz.ods` links return an ODF content type and a zip file, but the zip does not start with the ODF `mimetype` entry, so the byte check cannot confirm it (it may still open as ODF; *unverified*). Those Slovenian links are export buttons ("izvoz" = export) offered next to xlsx and csv on the same pages, not documents published as ODF. The match rate is above the 90% bar set before the check, so **no number was changed**. `outputs/odf_sites.csv` lists the 32 sites with a sample link each.
- **Where ODF appears, one team chose it.** The ODF links cluster on single sites rather than spreading across a country's government: the Slovak Ministry of Tourism and Sports (32 links) and Ministry of Finance (15), Las Palmas de Gran Canaria (15) and Zaragoza (4 of 5 editable links) in Spain, and the French Ministry of Justice (6 of 11). This is descriptive; the data do not show why those teams chose ODF.

**Unknown links.** 26,060 links (7.3% of document links) had no recognisable extension. HEAD check of a 100-link sample: 46 HTML, 27 PDF, 10 images, 3 zip, 5 OOXML, 1 legacy, 0 ODF, 9 undetermined. So the unknown pool is mostly web pages and PDFs; about 6% are editable office files, and none of the sample was ODF.

**Homepage hosts: static vs rendered.** Static homepage HTML was parsed for 941 sites. A seeded sample of 100 was rendered with JavaScript (97 succeeded). In the sample, rendering raised the mean number of distinct third-party domains from 2.3 to 2.9, and 47 of 97 sites (48%) showed more third-party domains when rendered. The static figures in `homepage_hosts.csv` and the chart therefore **undercount** JS-loaded hosts. The rendered pass was run twice: the first run's parser read the HTML-escaped body that `json_response` returns and found no tags (only 23 sites got any host, from the XHR list). The bug was fixed, the rendered rows were deleted and the sample re-rendered.


**Bugs found in analysis code and fixed before these numbers.** Sites with no document links at all were labelled `usable` because of a column-name clash in `site_metrics` (no effect on A, B or C, which already filtered on known documents; it only changed the site status counts).

## 7b. Changes from the original plan

Made on 2026-12-11 to fit a lower credit budget. All are logged here so the numbers stay interpretable.

| Change | Original plan | Used |
|---|---|---|
| Pages per site | random sample of 200 | adaptive prefix of the same seeded draw: batches of 25, stop at convergence, 100 pages, 100 pages with no documents, 250 credits, or >70% failures in the first 20 |
| Sitemap documents per site | 30 | 10 |
| Retries | up to 3 per route | one retry (timeouts/connection errors only), then one escalation; 404 never retried |
| LU route | basic → residential | residential from the start |
| robots.txt 5xx | disallow all | 3 retries (last on a higher route), then disallow all, listed in `data/robots_unreachable.csv` |
| robots.txt parser | `urllib.robotparser` (first match) | RFC 9309 longest match (bug found in the full run's first minutes) |
| Stale sitemaps / cross-domain homepage redirects | not handled | BFS fallback / redirect domain added to scope (§4) |
| Homepage third-party hosts | JS-rendered homepage for every site | static-HTML hosts for all sites, plus a seeded 100-site rendered sample to measure what JS adds (§7) |
| Anchor-declared types | sensitivity only | promoted only if the 100-link HEAD check matches ≥95% (§5) |
| Homepage fetches | | missing homepages fetched in parallel; rendered-sample bug fixed and sample re-rendered (§7) |
| Pilot sites (30) | | crawled under the original rules (200 pages, 30 sitemap docs) and kept, except FR0342, SE0971 and SE0985, which were re-crawled under the new rules |

The page cap was chosen by replaying the pilot data under caps of 150, 100 and 80 pages; the analyst chose 100.

## 7c. Changes after review (12 Dec 2026)

| Item | Before | After |
|---|---|---|
| Small-sample robustness | A only | `A_odf_share_min5` and `sites_min5` added to `country_ranking.csv` and `country_vs_policy.csv`; A unchanged |
| ODF concentration | not shown | `odf_sites` and `one_site` added; chart labels read "x of n sites link ODF" and mark "one site" |
| Site-mean vs pooled | pooled in CSV only | both in the ranking and policy charts; gap > 5 points flagged (MT, ES) |
| Policy levels | `unclear` (22), NL `mandate` | `not checked` (22), NL `comply-or-explain`; BE scope, PT/FR/DE single-site notes in the chart footnote |
| Pooled format split | 49% OOXML / 50% legacy in FINDINGS | removed from public lines; the five largest legacy sites hold 65% of pooled legacy links (Seville 4,205; Lower Silesia 3,111; Valladolid 844; Lower Austria 524; Telšiai 321). Per-site 72% / 26% used |
| Coverage wording | "999 sites checked" | 999 targeted, 932 returned pages, 817 document links, 477 editable links, 67 no pages |
| Verification | hand check had no ODF | stratified check of all ODF links + 50 OOXML + 50 legacy (§7) |
| Route needs | not reported | `route_needs_by_country.csv`; 30-site route re-test (§3) |
| Credits | one estimate | all usage figures removed from the documents pending a dashboard check |
| Scope | all 999 sites | `in_scope` flag (994); headline reported both ways |
| Shared domains | not checked | shared page URLs counted once in a sensitivity view |
| Policy | SK, PL, IT, DK `not checked` | `both allowed, neither required` |
| ODF confirmation | 30 of 32 sites verified | 32 link / 30 content type / 28 content-confirmed; Slovenian `izvoz.ods` export note |
| Credits and geo-blocking | figures and claim in text | removed |

## 8. What the data can and cannot support

Can: the share of editable document links on the sampled pages that are ODF versus Microsoft formats, by country, and how that compares with each country's stated policy (descriptively).

Cannot: anything about documents not linked on the sampled pages, internal government use, or whole sites (≤100 pages fetched per site in the full run, ≤200 for the 30 pilot sites); that a country "uses Word" internally; that sites with no document links have no ODF; any causal effect of policy.

## 9. Unverified items (summary)

- Exit country of individual "geo" requests.
- Why most `lst.se` pages return 404 (outdated Wikidata URLs is our guess).
- Policy rows marked unverified in `policy.csv` notes, plus the current status of BE, NL and PT rules.
- Wikidata population and typing; city ranks were not cross-checked with Eurostat.
- Provider headquarters in `data/providers.csv` (hand-maintained lookup).
- XHR hosts on homepages: included only if the ScrapeOps `json_response` wrapper lists them (the `xhr` field was empty in the response we inspected).
- Why 199 sites needed the geo route during the crawl (§3).
