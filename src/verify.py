"""Link verification by HTTP headers (direct HEAD, GET-with-Range fallback; no body downloaded).

unknown: up to 100 random 'unknown' links across the run -> content type -> inferred group.
hand:    100 random URL-classified doc links -> outputs/handcheck_100.csv (page URL, link URL, assigned
         format, plus what the headers say) for eyeballing.
anchor:  100 random extensionless links with an anchor-declared type -> does the real content type match?
         >= 95% match (of links that answered) promotes anchor hints into the primary metric
         (data/anchor_check.json records the decision; analysis reads it).
Direct requests from the analyst's machine (no proxy, no credits), 1 request at a time per host.
"""
import asyncio, random, re, sys
from collections import defaultdict
from urllib.parse import urlsplit

import httpx
import pandas as pd

from .classify import FORMAT, MIME_EXT
from .db import ROOT, connect

SEED = 20261210
UA = "Mozilla/5.0 (compatible; OpenDocsEuropeIndex/0.1; research link check)"
_fn = re.compile(r'filename\*?=(?:UTF-8\'\')?"?([^";]+)', re.I)


def group_from_headers(ctype: str, disp: str):
    ct = (ctype or "").split(";")[0].strip().lower()
    if ct in MIME_EXT:
        return MIME_EXT[ct], FORMAT[MIME_EXT[ct]]
    m = _fn.search(disp or "")
    if m:
        ext = m.group(1).rsplit(".", 1)[-1].lower().strip()
        if ext in FORMAT:
            return ext, FORMAT[ext]
    if ct.startswith("text/html"):
        return None, "html"
    if ct in ("application/octet-stream", "binary/octet-stream", "application/force-download", ""):
        return None, "undetermined"
    return None, "other:" + ct


async def check(client, url, host_locks):
    err = ""
    async with host_locks[urlsplit(url).hostname]:
        for method, headers in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
            try:
                async with client.stream(method, url, headers={"User-Agent": UA, **headers}) as r:
                    if method == "HEAD" and r.status_code in (403, 405, 501):
                        continue
                    return r.status_code, r.headers.get("content-type", ""), r.headers.get("content-disposition", "")
            except Exception as e:
                err = type(e).__name__
        return None, "", f"error:{err}"


async def run_checks(urls):
    locks = defaultdict(lambda: asyncio.Semaphore(1))
    async with httpx.AsyncClient(timeout=30, follow_redirects=True, verify=True) as client:
        return await asyncio.gather(*(check(client, u, locks) for u in urls))


def unknown():
    con = connect()
    rows = con.execute("SELECT site_id, link_url FROM doc_links WHERE format_group='unknown' ORDER BY 1, 2").fetchall()
    sample = random.Random(SEED).sample(rows, min(100, len(rows)))
    res = asyncio.run(run_checks([u for _, u in sample]))
    con.execute("DELETE FROM unknown_checks")
    for (sid, u), (st, ct, cd) in zip(sample, res):
        con.execute("INSERT INTO unknown_checks VALUES (?,?,?,?,?,?)", [u, sid, st, ct[:120], cd[:200],
                                                                       group_from_headers(ct, cd)[1]])
    print(con.execute("SELECT inferred_group, count(*) FROM unknown_checks GROUP BY 1 ORDER BY 2 DESC").fetchall())
    print("unknown links total:", len(rows))


def hand():
    con = connect()
    rows = con.execute("""SELECT site_id, page_url, link_url, ext, format_group FROM doc_links
                          WHERE format_group IN ('ODF','OOXML','legacy','PDF') ORDER BY 1, 3""").fetchall()
    sample = random.Random(SEED + 1).sample(rows, min(100, len(rows)))
    res = asyncio.run(run_checks([r[2] for r in sample]))
    out = []
    for (sid, page, u, ext, grp), (st, ct, cd) in zip(sample, res):
        hext, hgrp = group_from_headers(ct, cd)
        verdict = ("match" if hgrp == grp else "undetermined" if hgrp in ("undetermined",) or st is None or st >= 400
                   else "mismatch")
        out.append(dict(site_id=sid, page_url=page, link_url=u, ext=ext, format_group=grp, http_status=st,
                        content_type=ct[:120], content_disposition=cd[:150], header_group=hgrp, verdict=verdict))
    df = pd.DataFrame(out)
    (ROOT / "outputs").mkdir(exist_ok=True)
    df.to_csv(ROOT / "outputs" / "handcheck_100.csv", index=False)
    print(df.verdict.value_counts().to_dict(), df.groupby("format_group").verdict.value_counts().to_dict())
    print(df[df.verdict == "mismatch"][["link_url", "format_group", "content_type"]].head(15).to_string())


def anchor():
    import json
    con = connect()
    rows = con.execute("""SELECT site_id, page_url, link_url, anchor_ext FROM doc_links
                          WHERE format_group='unknown' AND anchor_ext IS NOT NULL ORDER BY 1, 3""").fetchall()
    sample = random.Random(SEED + 2).sample(rows, min(100, len(rows)))
    res = asyncio.run(run_checks([r[2] for r in sample]))
    out = []
    for (sid, page, u, aext), (st, ct, cd) in zip(sample, res):
        hext, hgrp = group_from_headers(ct, cd)
        declared = FORMAT.get(aext, "other")
        answered = st is not None and st < 400
        out.append(dict(site_id=sid, page_url=page, link_url=u, anchor_ext=aext, declared_group=declared,
                        http_status=st, content_type=ct[:120], content_disposition=cd[:150], header_group=hgrp,
                        match=answered and hgrp == declared, answered=answered))
    df = pd.DataFrame(out)
    (ROOT / "outputs").mkdir(exist_ok=True)
    df.to_csv(ROOT / "outputs" / "anchor_check.csv", index=False)
    n_ans = int(df.answered.sum()) if len(df) else 0
    rate = float(df.match.sum() / n_ans) if n_ans else 0.0
    dec = dict(population=len(rows), sampled=len(df), answered=n_ans, matched=int(df.match.sum()) if len(df) else 0,
               match_rate=round(rate, 4), threshold=0.95, promoted=bool(n_ans >= 50 and rate >= 0.95),
               by_declared=df.groupby("declared_group").match.agg(["sum", "count"]).to_dict("index") if len(df) else {})
    (ROOT / "data" / "anchor_check.json").write_text(json.dumps(dec, indent=1, default=int))
    print(dec)


if __name__ == "__main__":
    {"unknown": unknown, "hand": hand, "anchor": anchor}[sys.argv[1]]()
