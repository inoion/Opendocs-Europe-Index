# Findings: OpenDocs Europe Index

Crawl of 10–11 Dec 2026, in a sample of up to 100 pages per site. Coverage: 999 government sites targeted (37 per EU-27 country). 932 returned pages and 817 showed document links. 477 showed editable office-document links. 67 returned no pages: 45 because of robots.txt, 19 failed and 3 were blocked. Shares are computed per site first and then averaged within each country. Method, caveats and unverified items are in `METHOD.md`, and every number comes from `outputs/`.

Five sites are not EU-27 government bodies: Uppsala University, the International Court of Justice and three Northern Cyprus municipalities. They are flagged `in_scope = false` and kept in the tables. The headlines below are given for all 999 sites and for the 994 in scope.

## Three headline numbers

1. **3.9%**: in a sample of up to 100 pages per site, 32 of the 817 sites with document links linked to at least one ODF file (.odt/.ods/.odp). For the 994 in-scope sites it is 32 of 813 (3.9%). Of the 32 sites, 30 served the ODF content type and 28 are content-confirmed.
2. **1.7%**: ODF's share of editable office-document links on the average site, with OOXML at 72% and legacy Microsoft formats at 26%. This covers 477 sites with editable links, or 474 in scope, where the shares are the same. On sites with at least 5 editable links (315 sites), ODF is 1.5%.
3. **85%**: PDF's share of all document links on the average site, the same for all sites and in scope. PDF is kept out of the editable figures above.

## Findings (max 10)

- **ODF is rare everywhere we looked.** 147 of 27,459 editable document links were ODF. Do not quote a pooled OOXML/legacy split. Five sites hold 65% of pooled legacy links (Seville alone has 4,205 .xls links), and Uppsala University alone holds 5.4% of all pooled editable links. Use the per-site 72% / 26%.
- **In 12 of 27 countries, no ODF link appeared in a sample of up to 100 pages per site:** AT, CY, DK, FI, HU, IE, LT, LU, NL, PL, RO and SE. This means "none seen on the sampled pages", not "no ODF on the site".
- **ODF appears where one team chose it.** The links cluster on single sites, not across a country's government:
  - Slovakia: the Ministry of Tourism and Sports (32 ODF links) and the Ministry of Finance (15).
  - Spain: Las Palmas de Gran Canaria (15) and Zaragoza (4 of 5 editable links).
  - France: the Ministry of Justice (6 of 11).

  Nine countries' ODF share comes from one site: PT, FR, DE, CZ, BE, HR, BG, LV and MT. Malta's 20% is a single site with 4 of 4 links and should not lead. The data do not show why those teams chose ODF.
- **Country figures rest on few sites.**
  - Spain 11.3% (5 of 30 sites link ODF; pooled 0.5%).
  - Italy 8.0% (6 of 26).
  - Slovakia 4.4% (5 of 34).
  - The list of the 32 sites is in `outputs/odf_sites.csv`.
- **Slovenia's ODF links are export buttons.** The `izvoz.ods` ("export") links on gov.si are offered next to xlsx and csv on the same pages, not documents published as ODF.
- **Countries with an ODF policy of their own.** This is descriptive only and makes no claim about whether policy affects ODF use.
  - Portugal (Law 36/2011 and RNID, mandate): 5.5%, all from the National Library.
  - Belgium (2006 rule, federal departments only): 0.8%, all from one commune, Anderlecht.
  - Netherlands (comply-or-explain list, 2009 source): no ODF seen.
  - Germany (target): 2.4%, from Schleswig-Holstein.
  - France (recommendation): 3.9%, from the Ministry of Justice.
  - Where both formats are allowed and neither is required: Italy 8.0%, Slovakia 4.4%, Poland 0% and Denmark 0%.
  - Policy was not checked for the other 18 countries.
- **Legacy Microsoft formats are still common.** On the average site with editable links, .doc/.xls/.ppt make up 60% in Greece (28 sites), 50% in Bulgaria (21), 44% in Poland (17), 44% in Czechia (19) and 43% in Romania (28). OOXML leads legacy in 24 of 27 countries. In a check of 50 OOXML and 50 legacy links, 98.0% and 95.9% of the live links matched their extension.
- **Shared portals don't change the picture.** Some sites share a portal (gov.si, gov.mt, gov.cy and others), so 411 page URLs appeared under more than one site. Counting each page and each document link once moves A and B by less than 0.1 point. The 32 ODF sites stay 32.
- **Coverage gaps.** 67 sites returned no pages and 115 showed no document links. Of the 26,060 links with no file extension, a checked sample of 100 contained no ODF file. Ten countries have fewer than 15 sites with editable links and are flagged low-confidence: AT, DE, DK, FI, FR, LU, MT, NL, PT and SE.
- **Scope.** These are links on sampled public web pages. They say nothing about internal document use, about documents not linked from those pages, or about why a country's numbers look the way they do. Third-party hosts on homepages are a side finding, covered in `METHOD.md` and `chart_homepage_hosts.png`.

## Hooks

- **Blog / press line:** We sampled up to 100 pages on each of 999 EU government websites. On the 477 sites that linked editable office documents, ODF made up 1.7% of those links on the average site. Only 32 of the 817 sites with any document links linked even one ODF file, usually because one team chose it.
- **LinkedIn:** Across 77,000 pages on 932 EU government websites, the average site's editable downloads were 98% Word, Excel and PowerPoint formats, old and new. The open ODF format made up 1.7%, and in 12 of 27 countries we found none in our sample.
- **Reddit r/europe:** [OC] Which document formats do EU government websites link to? ODF is 1.7% of editable office files on the average site (477 sites, 27 countries, up to 100 pages each)
- **Hacker News:** 32 of 817 EU government websites linked any ODF document in a 100-page sample
