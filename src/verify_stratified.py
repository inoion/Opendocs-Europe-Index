"""Stratified link check through ScrapeOps (basic route first, then geo; no residential).

links: all ODF links + a seeded 50 OOXML and 50 legacy links, balanced across countries (max 5 per site).
       For each: HTTP status, content type, whether the content type matches the extension's group, and
       whether the file's first bytes match the group (ODF zip with an opendocument 'mimetype' entry,
       OOXML zip with [Content_Types].xml, legacy OLE2 header). -> outputs/handcheck_stratified.csv,
       outputs/odf_sites.csv
routes: homepages of 30 seeded sites that needed the geo route, fetched once via basic and once via geo
        (no escalation). -> outputs/route_test_30.csv
Credits are logged in `fetches` (kind='verify' / 'route_test'); the run stops at VERIFY_CAP credits.
"""
import asyncio, random, sys

import pandas as pd

from .db import ROOT, connect
from .config import redact
from .fetcher import Fetcher, BudgetExhausted

SEED = 20261212
VERIFY_CAP = 1500
OUT = ROOT / "outputs"
CT = {"ODF": ("application/vnd.oasis.opendocument.",),
      "OOXML": ("application/vnd.openxmlformats-officedocument.",),
      "legacy": ("application/msword", "application/vnd.ms-excel", "application/vnd.ms-powerpoint")}


def sniff(body: bytes) -> str:
    if not body:
        return "empty"
    if body[:4] == b"PK\x03\x04":
        if b"mimetypeapplication/vnd.oasis.opendocument" in body[:200]:
            return "ODF"
        if b"[Content_Types].xml" in body or b"word/" in body[:4096] or b"xl/" in body[:4096] or b"ppt/" in body[:4096]:
            return "OOXML"
        return "zip_other"
    if body[:8] == bytes.fromhex("D0CF11E0A1B11AE1"):
        return "legacy"
    if body[:5] == b"%PDF-":
        return "PDF"
    head = body[:512].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")) or b"<html" in head:
        return "html"
    return "other"


def sample_links(con):
    odf = con.execute("""SELECT d.site_id, s.country_iso2, d.page_url, d.link_url, d.ext, d.format_group
                         FROM doc_links d JOIN sites s USING(site_id) WHERE format_group='ODF'
                         ORDER BY 1, 4""").fetchall()
    rnd = random.Random(SEED)
    picked = []
    for grp in ("OOXML", "legacy"):
        rows = con.execute("""SELECT d.site_id, s.country_iso2, d.page_url, d.link_url, d.ext, d.format_group
                              FROM doc_links d JOIN sites s USING(site_id) WHERE format_group=?
                              ORDER BY 1, 4""", [grp]).fetchall()
        by_c = {}
        for r in rows:
            by_c.setdefault(r[1], []).append(r)
        queues = {}
        for c, rs in by_c.items():
            rnd.shuffle(rs)
            per_site, q = {}, []
            for r in rs:
                if per_site.get(r[0], 0) < 5:
                    per_site[r[0]] = per_site.get(r[0], 0) + 1
                    q.append(r)
            queues[c] = q
        countries = sorted(queues)
        rnd.shuffle(countries)
        out = []
        while len(out) < 50 and any(queues.values()):
            for c in countries:
                if queues[c] and len(out) < 50:
                    out.append(queues[c].pop(0))
        picked += out
    return odf + picked


async def check_links(con, rows):
    f = Fetcher(con, max_conc=40, allow_residential=False)
    start = f.spent
    iso = dict(con.execute("SELECT site_id, domain FROM sites").fetchall())

    async def one(r):
        sid, cc, page, url, ext, grp = r
        if f.spent - start >= VERIFY_CAP:
            return dict(status=None, error="verify cap reached")
        try:
            res = await f.get(sid, url, "verify", cc, iso.get(sid, ""))
        except BudgetExhausted as e:
            return dict(status=None, error=str(e))
        ct = (res.ctype or "").split(";")[0].strip().lower()
        return dict(status=res.status, route=res.mode, content_type=ct, bytes=len(res.body or b""),
                    error=res.error, sniff=sniff(res.body if res.ok else b""))

    try:
        res = await asyncio.gather(*(one(r) for r in rows))
    finally:
        await f.close()
    print(f"credits this run: {f.spent - start:.0f}")
    out = []
    for r, x in zip(rows, res):
        sid, cc, page, url, ext, grp = r
        live = x.get("status") == 200
        ct = x.get("content_type") or ""
        out.append(dict(site_id=sid, country_iso2=cc, page_url=page, link_url=url, ext=ext, format_group=grp,
                        http_status=x.get("status"), route=x.get("route"), content_type=ct,
                        bytes=x.get("bytes"), live=live,
                        ctype_match=live and ct.startswith(CT[grp]),
                        content_group=x.get("sniff") if live else None,
                        content_match=live and x.get("sniff") == grp,
                        verdict=("dead" if x.get("status") in (404, 410) else
                                 "no_answer" if not live else
                                 "match" if (ct.startswith(CT[grp]) or x.get("sniff") == grp) else "mismatch"),
                        error=redact(x.get("error") or "")[:150]))
    return pd.DataFrame(out)


def links():
    con = connect()
    rows = sample_links(con)
    print("links to check:", len(rows))
    df = asyncio.run(check_links(con, rows))
    df.to_csv(OUT / "handcheck_stratified.csv", index=False)
    for g, d in df.groupby("format_group"):
        lv = d[d.live]
        print(g, dict(n=len(d), live=len(lv), dead=int((d.verdict == "dead").sum()),
                      no_answer=int((d.verdict == "no_answer").sum()),
                      ctype_match=int(lv.ctype_match.sum()), content_match=int(lv.content_match.sum()),
                      match=int((d.verdict == "match").sum()),
                      match_rate_live=round((d.verdict == "match").sum() / max(len(lv), 1), 4)),
              d[d.live].content_group.value_counts().to_dict())
    # one row per ODF site with a sample link (prefer a verified one)
    sm = con.execute("SELECT site_id, country_iso2, name, domain, homepage_url, odf, editable FROM site_metrics WHERE odf>0").df()
    o = df[df.format_group == "ODF"].copy()
    o["rank"] = (~o.verdict.eq("match")).astype(int)
    o = o.sort_values(["site_id", "rank", "link_url"])
    agg = o.groupby("site_id").agg(odf_links_checked=("link_url", "size"),
                                   odf_links_verified=("verdict", lambda v: int((v == "match").sum())),
                                   odf_links_dead=("verdict", lambda v: int((v == "dead").sum()))).reset_index()
    first = o.groupby("site_id").first().reset_index()[["site_id", "link_url", "page_url", "verdict"]]
    first.columns = ["site_id", "sample_odf_link", "found_on_page", "sample_link_verdict"]
    sm.merge(agg, on="site_id").merge(first, on="site_id").sort_values(["country_iso2", "site_id"]) \
        .to_csv(OUT / "odf_sites.csv", index=False)


async def route_test(con, n=30):
    sites = con.execute("""SELECT site_id, country_iso2, domain, homepage_url FROM site_metrics
                           WHERE needed_geo ORDER BY site_id""").fetchall()
    pick = random.Random(SEED + 1).sample(sites, min(n, len(sites)))
    f = Fetcher(con, max_conc=30, allow_residential=False)
    start = f.spent
    import time

    async def one(sid, cc, url, mode):
        async with f.sem:
            t0 = time.monotonic()
            r = await f._one(url, mode, cc.lower())
            r.mode = mode
            f._log(sid, url, "route_test", mode, cc.lower() if mode == "geo" else None, 1, r, time.monotonic() - t0)
        return r

    out = []
    try:
        for mode in ("basic", "geo"):
            res = await asyncio.gather(*(one(s, c, u, mode) for s, c, d, u in pick))
            for (s, c, d, u), r in zip(pick, res):
                out.append(dict(site_id=s, country_iso2=c, homepage_url=u, route=mode, status=r.status,
                                ok=r.ok, error=redact(r.error or "")[:120]))
    finally:
        await f.close()
    print(f"credits this run: {f.spent - start:.0f}")
    df = pd.DataFrame(out)
    df.to_csv(OUT / "route_test_30.csv", index=False)
    w = df.pivot(index="site_id", columns="route", values="ok")
    print("basic ok:", int(w.basic.sum()), "geo ok:", int(w.geo.sum()), "both:", int((w.basic & w.geo).sum()),
          "geo only:", int((~w.basic & w.geo).sum()), "basic only:", int((w.basic & ~w.geo).sum()),
          "neither:", int((~w.basic & ~w.geo).sum()), "of", len(w))


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "links":
        links()
    elif cmd == "routes":
        asyncio.run(route_test(connect()))
