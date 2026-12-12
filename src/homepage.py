"""Homepage third-party hosts.

  static   : hosts referenced in the plain (not JS-rendered) homepage HTML already stored by the crawler,
             for every site; missing homepages are fetched once on the learned route (1 credit).
  rendered : JS-rendered fetch (render_js, 10 credits per docs) for a seeded sample of 100 sites, to
             measure how many third-party hosts JavaScript adds that the static HTML misses.

  python -m src.homepage static
  python -m src.homepage render [--n 100]

Collects hosts referenced by the *rendered DOM*: script, img, link (stylesheet/preload/icon/font),
iframe, source, video, audio, embed, object, and url(...) in inline <style>/style="". If the
json_response wrapper exposes XHR requests, their hosts are added (resource_type='xhr').

"""
import argparse, asyncio, csv, json, re, sys
import gzip, html as html_lib
from urllib.parse import urljoin, urlsplit, urlencode

import httpx
from selectolax.lexbor import LexborHTMLParser

from .classify import registrable
from .config import api_key, redact
from .db import ROOT, connect

API = "https://proxy.scrapeops.io/v1/"
_url_css = re.compile(r"url\(\s*['\"]?([^'\")]+)", re.I)
_abs = re.compile(r"https?://[^\s\"'<>)]+")


def load_providers():
    with (ROOT / "data" / "providers.csv").open(encoding="utf-8") as f:
        return {r["registrable"]: (r["provider"], r["provider_hq"]) for r in csv.DictReader(f)}


def provider_for(host, reg, prov):
    if host in prov:
        return prov[host]
    return prov.get(reg, (None, None))


def resources(html: str, base: str):
    t = LexborHTMLParser(html)
    out = []
    sel = [("script[src]", "src", "script"), ("img[src]", "src", "image"), ("iframe[src]", "src", "iframe"),
           ("source[src]", "src", "media"), ("video[src]", "src", "media"), ("audio[src]", "src", "media"),
           ("embed[src]", "src", "embed"), ("object[data]", "data", "embed"), ("link[href]", "href", "link")]
    for css, attr, kind in sel:
        for n in t.css(css):
            v = (n.attributes.get(attr) or "").strip()
            if kind == "link":
                rel = (n.attributes.get("rel") or "").lower()
                if not any(k in rel for k in ("stylesheet", "preload", "icon", "preconnect", "dns-prefetch",
                                              "modulepreload", "prefetch")):
                    continue
                kind_ = "font/style" if ("stylesheet" in rel or n.attributes.get("as") == "font") else "link"
            else:
                kind_ = kind
            out.append((v, kind_))
    for n in t.css("img[srcset], source[srcset]"):
        for part in (n.attributes.get("srcset") or "").split(","):
            if part.strip():
                out.append((part.strip().split()[0], "image"))
    for n in t.css("style"):
        out += [(u, "font/style") for u in _url_css.findall(n.text() or "")]
    for n in t.css("[style]"):
        out += [(u, "image") for u in _url_css.findall(n.attributes.get("style") or "")]
    res = []
    for v, k in out:
        if not v or v.startswith(("data:", "blob:", "javascript:", "about:")):
            continue
        u = urljoin(base, v)
        h = urlsplit(u).hostname
        if h:
            res.append((h.lower(), k))
    return res


async def render_one(client, key, site_id, home, sem):
    async with sem:
        p = {"api_key": key, "url": home, "render_js": "true", "json_response": "true"}
        try:
            r = await client.get(API + "?" + urlencode(p), timeout=180)
        except Exception as e:
            return site_id, None, None, None, redact(f"{type(e).__name__}: {e}")[:200]
        body, xhr, credits = r.text, [], None
        try:
            j = r.json()
            body = html_lib.unescape(j.get("body") or "")  # json_response returns the DOM HTML-escaped
            xhr = j.get("xhr") or []
            credits = j.get("sops_api_credits")
        except Exception:
            m = re.search(r'"sops_api_credits"\s*:\s*([0-9.]+)', r.text)
            credits = float(m.group(1)) if m else None
        return site_id, r.status_code, body, (xhr, credits), None


def insert_hosts(con, prov, sid, home, res, method):
    own = registrable(urlsplit(home).hostname or "")
    seen = set()
    for h, kind in res:
        if (h, kind) in seen:
            continue
        seen.add((h, kind))
        reg = registrable(h)
        pname, hq = provider_for(h, reg, prov)
        con.execute("INSERT INTO homepage_hosts VALUES (?,?,?,?,?,?,?,?)",
                    [sid, h, reg, kind, reg != own, pname, hq, method])


async def run_static():
    import gzip
    from .fetcher import Fetcher
    con = connect()
    prov = load_providers()
    con.execute("DELETE FROM homepage_hosts WHERE method='static'")
    rows = con.execute("SELECT site_id, country_iso2, homepage_url FROM sites ORDER BY site_id").fetchall()
    f = Fetcher(con)
    n_ok = n_fetched = n_missing = 0

    def body(sid, home):
        return con.execute("SELECT body_path FROM fetches WHERE site_id=? AND url=? AND body_path IS NOT NULL "
                           "ORDER BY fetch_id DESC LIMIT 1", [sid, home]).fetchone()
    blocked = {r[0] for r in con.execute("SELECT site_id FROM site_status WHERE stop_reason LIKE 'blocked%'").fetchall()}
    need = [(sid, iso2, home) for sid, iso2, home in rows if sid not in blocked and not body(sid, home)]
    print(f"homepages to fetch: {len(need)}", flush=True)

    async def one(sid, iso2, home):
        try:
            r = await f.get(sid, home, "homepage", iso2, urlsplit(home).hostname)
            if r.ok:
                f.save_body(sid, r)
        except Exception as e:  # noqa: BLE001 - logged per site, never silent
            print(f"[{sid}] homepage fetch error: {type(e).__name__}", flush=True)
    await asyncio.gather(*(one(*x) for x in need))
    n_fetched = len(need)
    for sid, iso2, home in rows:
        bp = body(sid, home)
        if not bp:
            n_missing += 1
            continue
        html = gzip.decompress((ROOT / bp[0]).read_bytes()).decode("utf-8", "replace")
        insert_hosts(con, prov, sid, home, resources(html, home), "static")
        n_ok += 1
    await f.close()
    print(f"static homepage hosts: {n_ok} sites parsed, {n_fetched} homepages fetched now, "
          f"{n_missing} without homepage HTML; credits total {f.spent:.0f}")
    con.close()


async def run(n=100, conc=20, seed=20261210):
    """Render a seeded sample of n sites that have static homepage hosts."""
    import random
    from .config import max_credits
    con = connect()
    key = api_key()
    prov = load_providers()
    pool = [r[0] for r in con.execute("SELECT DISTINCT site_id FROM homepage_hosts WHERE method='static' "
                                      "ORDER BY 1").fetchall()]
    sample = sorted(random.Random(seed).sample(pool, min(n, len(pool))))
    (ROOT / "data" / "render_sample.txt").write_text("\n".join(sample) + "\n")
    spent = con.execute("SELECT coalesce(sum(credits),0) FROM fetches").fetchone()[0]
    done = {r[0] for r in con.execute("SELECT DISTINCT site_id FROM homepage_hosts WHERE method='rendered'").fetchall()}
    homes = dict(con.execute("SELECT site_id, homepage_url FROM sites").fetchall())
    todo = [s for s in sample if s not in done]
    if spent + 10 * len(todo) > max_credits():
        sys.exit(f"render pass would pass MAX_CREDITS ({spent:.0f} + {10*len(todo)}): ask first")
    print(f"homepages to render: {len(todo)} (~{10*len(todo)} credits)", flush=True)
    sem = asyncio.Semaphore(conc)
    fid = con.execute("SELECT coalesce(max(fetch_id),0) FROM fetches").fetchone()[0]
    credits_seen = []
    async with httpx.AsyncClient() as client:
        tasks = [render_one(client, key, sid, homes[sid], sem) for sid in todo]
        for coro in asyncio.as_completed(tasks):
            sid, status, body, extra, err = await coro
            fid += 1
            credits = extra[1] if extra else None
            credits_seen.append(credits)
            est = credits if credits is not None else (10.0 if status not in (None, 400, 401, 403, 429, 500) else 0.0)
            con.execute("INSERT INTO fetches (fetch_id, site_id, url, kind, fetched_utc, proxy_mode, attempt, "
                        "http_status, proxy_status, bytes, credits, error) VALUES (?,?,?,?,now(),?,?,?,?,?,?,?)",
                        [fid, sid, homes[sid], "homepage_render", "render", 1, status, status,
                         len(body or ""), est, err])
            if status != 200 or not body:
                continue
            d = ROOT / "data" / "raw" / sid
            d.mkdir(parents=True, exist_ok=True)
            (d / "homepage_rendered.html.gz").write_bytes(gzip.compress(body.encode("utf-8")))
            res = resources(body, homes[sid])
            for x in (extra[0] if extra else []) or []:
                u = x.get("url") if isinstance(x, dict) else (x if isinstance(x, str) else None)
                h = urlsplit(u).hostname if u else None
                if h:
                    res.append((h.lower(), "xhr"))
            insert_hosts(con, prov, sid, homes[sid], res, "rendered")
    c = [x for x in credits_seen if x is not None]
    print(f"rendered {len(credits_seen)}; credits reported for {len(c)}; mean credits/site "
          f"{(sum(c) / len(c)) if c else 'n/a'}")
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mode", choices=["static", "render"])
    ap.add_argument("--n", type=int, default=100)
    a = ap.parse_args()
    asyncio.run(run_static() if a.mode == "static" else run(a.n))
