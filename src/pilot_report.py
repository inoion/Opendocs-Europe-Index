"""Pilot gate numbers + independent extraction check on 10 random saved pages.

  python -m src.pilot_report [--sites-file data/pilot_sites.txt]
"""
import gzip, random, sys
from urllib.parse import urljoin

import lxml.html

from .classify import classify, normalise
from .db import ROOT, connect

SEED = 20261210


def independent_docs(html: bytes, page_url: str):
    """Second extractor (lxml, not selectolax) used only as a cross-check."""
    doc = lxml.html.fromstring(html, base_url=page_url)
    base = doc.base_url or page_url
    out = set()
    for a in doc.iter("a"):
        h = (a.get("href") or "").strip()
        if not h or h.startswith(("#", "mailto:", "tel:", "javascript:", "data:")):
            continue
        u = urljoin(base, h).split("#", 1)[0]
        if u.startswith("http") and (c := classify(u)) and c[1] != "unknown":
            out.add(normalise(u))
    return out


def main():
    con = connect()
    ids = (ROOT / "data" / "pilot_sites.txt").read_text().split()
    q = lambda sql, *a: con.execute(sql, *a).fetchall()
    con.execute("CREATE OR REPLACE TEMP TABLE p AS SELECT unnest(?::VARCHAR[]) AS site_id", [ids])
    (n_sites,), = q("SELECT count(*) FROM site_status JOIN p USING(site_id)")
    ok, tot = q("SELECT count(*) FILTER (ok), count(*) FROM pages JOIN p USING(site_id)")[0]
    print(f"sites finished: {n_sites}/{len(ids)}")
    print(f"pages fetched ok: {ok}/{tot} = {ok / max(tot, 1):.1%}")
    print("per site:")
    for r in q("""SELECT s.site_id, st.discovery, st.sitemap_urls_found, st.pages_sampled, st.pages_ok,
                         st.pages_failed, st.robots_skipped, st.needed_geo, st.needed_residential,
                         (SELECT count(*) FROM doc_links d WHERE d.site_id=s.site_id) AS docs
                  FROM p s LEFT JOIN site_status st USING(site_id) ORDER BY 1"""):
        print("  ", *r)
    print("requests by mode/status:")
    for r in q("""SELECT proxy_mode, coalesce(cast(http_status AS VARCHAR), 'err') st, count(*), sum(bytes)
                  FROM fetches JOIN p USING(site_id) GROUP BY ALL ORDER BY 1, 3 DESC"""):
        print("  ", *r)
    billed = q("""SELECT count(*) FROM fetches JOIN p USING(site_id)
                  WHERE proxy_mode IN ('basic','geo') AND http_status IN (200,404)""")[0][0]
    resi_bytes = q("SELECT coalesce(sum(bytes),0) FROM fetches JOIN p USING(site_id) WHERE proxy_mode='residential'")[0][0]
    print(f"billed standard requests (200/404, 1 credit each per probe): {billed} "
          f"=> {billed / max(n_sites, 1):.0f} credits/site")
    print(f"residential response bytes (body only, excludes headers/TLS): {resi_bytes / 1e6:.1f} MB")
    sites_geo = q("SELECT count(*) FILTER (needed_geo), count(*) FILTER (needed_residential) FROM site_status JOIN p USING(site_id)")[0]
    print(f"sites needing geo: {sites_geo[0]}, residential: {sites_geo[1]}")
    print("doc links by group:", q("SELECT format_group, count(*) FROM doc_links JOIN p USING(site_id) GROUP BY 1 ORDER BY 2 DESC"))
    print("unknown with anchor hint:", q("SELECT anchor_ext, count(*) FROM doc_links JOIN p USING(site_id) WHERE format_group='unknown' GROUP BY 1 ORDER BY 2 DESC"))

    # Hand check: 10 random ok pages, compare extractor vs independent extractor
    pages = q("""SELECT pg.site_id, pg.page_url, f.body_path FROM pages pg JOIN p USING(site_id)
                 JOIN fetches f ON f.site_id=pg.site_id AND f.url=pg.page_url AND f.body_path IS NOT NULL
                 WHERE pg.ok ORDER BY 1, 2""")
    rng = random.Random(SEED)
    sample = rng.sample(pages, min(10, len(pages)))
    print("\nextraction check (pipeline vs independent lxml parse, URL-classified doc links):")
    agree = 0
    for site, url, path in sample:
        html = gzip.decompress((ROOT / path).read_bytes())
        mine = {r[0] for r in q("""SELECT link_norm FROM doc_links WHERE site_id=? AND page_url=?
                                   AND format_group <> 'unknown'""", [site, url])}
        # pipeline de-duplicates per site, so a link first seen on another page is not re-attributed here
        seen_elsewhere = {r[0] for r in q("""SELECT link_norm FROM doc_links WHERE site_id=? AND page_url<>?""", [site, url])}
        ind = independent_docs(html, url) - seen_elsewhere
        same = mine == ind
        agree += same
        print(f"  {'OK ' if same else 'DIFF'} {site} pipeline={len(mine)} independent={len(ind)} {url[:90]}")
        if not same:
            print("      only pipeline:", sorted(mine - ind)[:3], " only independent:", sorted(ind - mine)[:3])
    print(f"agreement: {agree}/{len(sample)}")


if __name__ == "__main__":
    main()
