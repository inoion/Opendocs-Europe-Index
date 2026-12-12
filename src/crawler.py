"""Per-site crawl: robots -> sitemaps -> stratified sample (<=200) or BFS depth 2 -> parse links.

Usage:
  python -m src.crawler --sites FR0001,DE0040 ...   # explicit list
  python -m src.crawler --pilot                     # sites listed in data/pilot_sites.txt
  python -m src.crawler --all [--retry-failed]
Restartable: finished sites (site_status) are skipped; fetched pages are skipped.
"""
import argparse, asyncio, gzip, hashlib, io, random, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from urllib.parse import urlsplit, urlunsplit

from lxml import etree

from .classify import classify, ext_of, extract_links, is_page_url, normalise, registrable
from .db import ROOT, connect
from .robots import Robots
from .fetcher import BudgetExhausted, FatalProxyError, Fetcher, SiteCapReached

GLOBAL_SEED = 20261210
MAX_PAGES = 200          # size of the seeded random draw (unchanged from the original plan)
PAGE_CAP = 100           # adaptive sampling cap (user decision 2026-12-11; was 200, then 150)
BATCH = 25
MIN_EDITABLE = 30        # stop when >= this many editable doc links ...
STABLE_PTS = 0.05        # ... and the ODF share moved < 5 points over the last batch
ZERO_DOC_PAGES = 100     # stop after this many pages with no document link of any kind
BLOCK_FIRST, BLOCK_RATE = 20, 0.70
MAX_SITEMAP_DOCS = 10
MAX_SITEMAP_DEPTH = 3
UA_TOKEN = "OpenDocsEuropeIndex"


def site_seed(site_id: str) -> int:
    return int(hashlib.sha256(f"{GLOBAL_SEED}:{site_id}".encode()).hexdigest()[:8], 16)


def maybe_gunzip(b: bytes) -> bytes:
    if b[:2] == b"\x1f\x8b":
        try:
            return gzip.decompress(b)
        except Exception:
            return b
    return b


def parse_sitemap(body: bytes):
    """Returns ('index'|'urlset'|None, [loc,...])."""
    body = maybe_gunzip(body).lstrip()
    try:
        root = etree.fromstring(body, parser=etree.XMLParser(recover=True, huge_tree=True,
                                                             resolve_entities=False, no_network=True))
    except Exception:
        return None, []
    if root is None:
        return None, []
    def local(e):
        return e.tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1].lower()  # no QName: tolerates 'ie:menuitem'
    tag = local(root)
    locs = [(e.text or "").strip() for e in root.iter() if isinstance(e.tag, str)
            and local(e) == "loc" and e.text]
    if tag == "sitemapindex":
        return "index", locs
    if tag == "urlset":
        return "urlset", locs
    return None, []


class Site:
    def __init__(self, row, shared_hosts, shared_regs=frozenset()):
        (self.site_id, self.iso2, self.level, self.name, self.domain, self.home, *_rest) = row
        p = urlsplit(self.home)
        self.host = p.hostname.lower()
        self.scheme = p.scheme
        self.reg = registrable(self.host)
        # if other sites share this registrable domain (e.g. *.gov.mt), stay on our own host
        self.host_only = self.reg in shared_regs
        # Scope: whole registrable domain, unless several sites share this host (e.g. gov.pl/web/x),
        # then the homepage's path directory.
        path = p.path or "/"
        if self.host.removeprefix("www.") in shared_hosts and path not in ("", "/"):
            d = path if path.endswith("/") else (path.rsplit("/", 1)[0] + "/" if "." in path.rsplit("/", 1)[-1] else path + "/")
            self.prefix = d
        else:
            self.prefix = None

    alias_rp = None
    alias = None  # registrable domain the homepage redirects to (set by the crawler, logged in discovery)

    def in_scope(self, url):
        p = urlsplit(url)
        if p.hostname and self.alias and registrable(p.hostname.lower()) == self.alias:
            return True
        if not p.hostname or registrable(p.hostname.lower()) != self.reg:
            return False
        same_host = p.hostname.lower().removeprefix("www.") == self.host.removeprefix("www.")
        if self.prefix:
            return same_host and (p.path or "/").startswith(self.prefix)
        if self.host_only:
            return same_host
        return True


class Crawler:
    def __init__(self, con, fetcher: Fetcher):
        self.con, self.f = con, fetcher
        self.progress = defaultdict(lambda: defaultdict(int))

    # ---------- robots ----------
    async def robots(self, s: Site):
        url = f"{s.scheme}://{s.host}/robots.txt"
        r = await self.f.get(s.site_id, url, "robots", s.iso2, s.host)
        if r.ok:
            text = maybe_gunzip(r.body).decode("utf-8", "replace")
            if "<html" in text[:500].lower():  # soft-404 HTML page: treat as no robots
                return Robots.allow_all(), [], "html_instead"
            rp = Robots(text, UA_TOKEN)
            return rp, rp.sitemaps, "ok"
        if r.status is not None and 400 <= r.status < 500 and r.status not in (401, 403, 429):
            return Robots.allow_all(), [], f"http_{r.status}"  # RFC 9309: 4xx => allow all
        # 401/403/429/5xx/timeouts after retries: strict reading, disallow all (listed, not bypassed)
        return Robots.disallow_all(), [], f"unavailable_{r.status or 'err'}"

    @staticmethod
    def allowed(rp, url):
        try:
            return rp.can_fetch(url)
        except Exception:
            return True

    # ---------- sitemaps ----------
    async def sitemaps(self, s: Site, rng, sm_urls):
        candidates = sm_urls or [f"{s.scheme}://{s.host}/sitemap.xml", f"{s.scheme}://{s.host}/sitemap_index.xml"]
        leaves = {}          # leaf sitemap url -> [page urls]
        file_urls = []
        budget = [MAX_SITEMAP_DOCS]

        async def walk(url, depth):
            if budget[0] <= 0 or depth > MAX_SITEMAP_DEPTH:
                return
            budget[0] -= 1
            r = await self.f.get(s.site_id, url, "sitemap", s.iso2, s.host)
            if not r.ok:
                return
            kind, locs = parse_sitemap(r.body)
            if kind == "index":
                kids = sorted(set(locs))
                rng.shuffle(kids)  # random subset of child sitemaps if > budget
                for k in kids:
                    if budget[0] <= 0:
                        break
                    await walk(k, depth + 1)
            elif kind == "urlset":
                pages = []
                for u in locs:
                    if not u.startswith("http"):
                        continue
                    if not is_page_url(u):
                        file_urls.append(u)
                    elif s.in_scope(u):
                        pages.append(u)
                leaves[url] = sorted(set(pages))

        tried_default = not sm_urls
        for c in candidates:
            await walk(c, 1)
            if tried_default and leaves:
                break
        return leaves, file_urls

    @staticmethod
    def stratified(leaves: dict, rng, n=MAX_PAGES):
        """Allocate n across leaf sitemaps proportional to size (min 1 each), sample within."""
        leaves = {k: v for k, v in leaves.items() if v}
        total = sum(len(v) for v in leaves.values())
        if total <= n:
            return sorted({u for v in leaves.values() for u in v})
        keys = sorted(leaves)
        alloc = {k: max(1, round(n * len(leaves[k]) / total)) for k in keys}
        # trim / top up to exactly n
        while sum(alloc.values()) > n:
            k = max(keys, key=lambda k: alloc[k]); alloc[k] -= 1
        while sum(alloc.values()) < n:
            k = max(keys, key=lambda k: len(leaves[k]) - alloc[k]); alloc[k] += 1
        out = set()
        for k in keys:
            out.update(rng.sample(leaves[k], min(alloc[k], len(leaves[k]))))
        return sorted(out)

    @staticmethod
    def draw_order(sample, seed):
        """Fixed random order of the drawn sample: adaptive stopping fetches a prefix of it."""
        order = sorted(sample)
        random.Random(seed ^ 0x5EED5EED).shuffle(order)
        return order

    # ---------- pages ----------
    async def fetch_page(self, s: Site, url, seen_docs, done_pages):
        if url in done_pages:
            return None
        r = await self.f.get(s.site_id, url, "page", s.iso2, s.host)
        ok = r.ok and ("html" in (r.ctype or "").lower() or not r.ctype)
        links, perr, ndoc = [], None, 0
        if ok:
            self.f.save_body(s.site_id, r)
            try:
                links = extract_links(r.body, str(url))
            except Exception as e:
                perr = f"{type(e).__name__}: {e}"[:200]
            rows = []
            for u, hint in links:
                c = classify(u)
                if not c:
                    if not hint:
                        continue
                    c = (ext_of(u) or "", "unknown")  # no URL evidence; anchor hint kept separately
                elif c[1] != "unknown":
                    hint = hint if hint != c[0] else None
                n = normalise(u)
                if n in seen_docs:
                    continue
                seen_docs.add(n)
                rows.append([s.site_id, url, u, n, c[0], c[1], "page", hint])
            if rows:
                self.con.executemany("INSERT INTO doc_links VALUES (?,?,?,?,?,?,?,?)", rows)
            links = [u for u, _ in links]
            ndoc = len(rows)
        status = r.status if r.status is not None else -1
        self.con.execute("INSERT OR REPLACE INTO pages VALUES (?,?,?,?,?,?,?)",
                         [s.site_id, url, status, ok, len(links), ndoc, perr])
        done_pages.add(url)
        self.progress[s.iso2]["pages_ok" if ok else "pages_fail"] += 1
        return links if ok else None

    # ---------- adaptive stopping ----------
    def _counts(self, site_id):
        r = self.con.execute(
            "SELECT count(*) FILTER (format_group='ODF'), count(*) FILTER (format_group IN ('ODF','OOXML','legacy')), "
            "count(*) FROM doc_links WHERE site_id=?", [site_id]).fetchone()
        return r[0], r[1], r[2]

    async def fetch_batches(self, s, urls, seen_docs, done_pages, state):
        """Fetch `urls` in order, BATCH at a time, until a stop rule fires. Returns True if stopped."""
        urls = [u for u in urls if u not in done_pages]  # restart: already fetched pages count in state
        i = 0
        while i < len(urls):
            if state["fetched"] >= PAGE_CAP:
                state["stop"] = "page_cap_100"; return True
            room = PAGE_CAP - state["fetched"]
            batch = urls[i:i + min(BATCH, room)]
            i += len(batch)
            res = await asyncio.gather(*(self.fetch_page(s, u, seen_docs, done_pages) for u in batch),
                                       return_exceptions=True)
            for x in res:
                if isinstance(x, (BudgetExhausted, FatalProxyError)):
                    raise x
            state["fetched"] += sum(1 for x in res if not isinstance(x, Exception))
            state["results"].extend((u, x) for u, x in zip(batch, res))
            if any(isinstance(x, SiteCapReached) for x in res):
                state["stop"] = "site_credit_cap_250"; return True
            if not state["block_checked"] and state["fetched"] >= BLOCK_FIRST:
                state["block_checked"] = True
                first = [u for u, _ in state["results"]][:BLOCK_FIRST]
                ok = self.con.execute(
                    f"SELECT count(*) FILTER (ok), count(*) FROM pages WHERE site_id=? AND page_url IN "
                    f"({','.join('?' * len(first))})", [s.site_id, *first]).fetchone()
                if ok[1] and (ok[1] - ok[0]) / ok[1] > BLOCK_RATE:
                    state["stop"] = f"blocked: {ok[1]-ok[0]} of first {ok[1]} page requests failed"
                    return True
            odf, ed, alldocs = self._counts(s.site_id)
            share = odf / ed if ed else None
            prev = state["prev_share"]
            if ed >= MIN_EDITABLE and prev is not None and abs(share - prev) < STABLE_PTS:
                state["stop"] = "converged"; return True
            state["prev_share"] = share
            if state["fetched"] >= ZERO_DOC_PAGES and alldocs == 0:
                state["stop"] = "no_docs_after_100"; return True
        return False

    def _stale(self, site_id):
        """>=10 failed pages, >=90% of them 404, and under 30% of all pages ok: the sitemap lists dead URLs."""
        ok, bad, n404 = self.con.execute(
            "SELECT count(*) FILTER (ok), count(*) FILTER (NOT ok), count(*) FILTER (http_status=404) "
            "FROM pages WHERE site_id=?", [site_id]).fetchone()
        return bad >= 10 and n404 >= 0.9 * bad and ok < 0.3 * (ok + bad)

    def stored_links(self, site_id, url):
        """Links of a page fetched in an earlier run, re-read from the raw layer (restart support)."""
        r = self.con.execute("SELECT body_path FROM fetches WHERE site_id=? AND url=? AND body_path IS NOT NULL "
                             "ORDER BY fetch_id DESC LIMIT 1", [site_id, url]).fetchone()
        if not r:
            return []
        try:
            body = gzip.decompress((ROOT / r[0]).read_bytes())
            return [u for u, _ in extract_links(body, url)]
        except Exception:
            return []

    async def bfs(self, s, rp, seen_docs, done_pages, skipped, state):
        frontier, seen = [s.home], {normalise(s.home)}
        for depth in range(0, 3):
            batch = []
            for u in frontier:
                h = (urlsplit(u).hostname or "").lower()
                use = s.alias_rp if (s.alias and registrable(h) == s.alias) else rp
                if not self.allowed(use, u):
                    skipped[0] += 1
                    continue
                batch.append(u)
            n0 = len(state["results"])
            prior = [(u, self.stored_links(s.site_id, u)) for u in batch if u in done_pages]
            if await self.fetch_batches(s, batch, seen_docs, done_pages, state):
                return
            if depth == 2:
                break
            nxt = []
            got = [links for _, links in prior + state["results"][n0:] if isinstance(links, list)]
            if depth == 0 and got and not any(s.in_scope(v) and is_page_url(v) for v in got[0]):
                # homepage redirected to another domain: adopt it if it dominates the homepage's links
                regs = Counter(registrable((urlsplit(v).hostname or "").lower()) for v in got[0] if is_page_url(v))
                if regs:
                    top, n = regs.most_common(1)[0]
                    if top and n >= 10 and n >= 0.3 * sum(regs.values()):
                        s.alias = top
                        hosts = Counter((urlsplit(v).hostname or "").lower() for v in got[0]
                                        if registrable((urlsplit(v).hostname or "").lower()) == top)
                        ah = hosts.most_common(1)[0][0]
                        r = await self.f.get(s.site_id, f"{s.scheme}://{ah}/robots.txt", "robots", s.iso2, ah)
                        if r.ok and "<html" not in r.body[:500].decode("utf-8", "replace").lower():
                            s.alias_rp = Robots(maybe_gunzip(r.body).decode("utf-8", "replace"), UA_TOKEN)
                        elif r.status is not None and 400 <= r.status < 500 and r.status not in (401, 403, 429):
                            s.alias_rp = Robots.allow_all()
                        else:
                            s.alias_rp = Robots.disallow_all()
            for links in got:
                for v in links:
                    if s.in_scope(v) and is_page_url(v):
                        n = normalise(v)
                        if n not in seen:
                            seen.add(n)
                            nxt.append(v)
            frontier = nxt
        state["stop"] = state["stop"] or "bfs_exhausted"

    async def crawl(self, s: Site):
        t0 = time.time()
        seed = site_seed(s.site_id)
        rng = random.Random(seed)
        done_pages = {r[0] for r in self.con.execute(
            "SELECT page_url FROM pages WHERE site_id=?", [s.site_id]).fetchall()}
        seen_docs = {r[0] for r in self.con.execute(
            "SELECT link_norm FROM doc_links WHERE site_id=?", [s.site_id]).fetchall()}
        state = {"fetched": len(done_pages), "results": [], "stop": None, "prev_share": None,
                 "block_checked": len(done_pages) >= BLOCK_FIRST}
        skipped, n_sm, discovery, home_ok = [0], 0, "none", None
        rp, sm_urls, robots_state = await self.robots(s)
        try:
            sm_urls = [u for u in sm_urls if s.in_scope(u) or registrable(urlsplit(u).hostname or "") == s.reg]
            leaves, file_urls = await self.sitemaps(s, rng, sm_urls)
            rows = []
            for u in file_urls:  # sitemap-listed files count as document links (source=sitemap)
                c = classify(u)
                if c and s.in_scope(u):
                    n = normalise(u)
                    if n not in seen_docs:
                        seen_docs.add(n)
                        rows.append([s.site_id, "(sitemap)", u, n, c[0], c[1], "sitemap", None])
            if rows:
                self.con.executemany("INSERT INTO doc_links VALUES (?,?,?,?,?,?,?,?)", rows)
            n_sm = sum(len(v) for v in leaves.values())
            stale = self._stale(s.site_id)
            if n_sm > 0:
                order = self.draw_order(self.stratified(leaves, rng), seed)
                allowed = []
                for u in order:
                    if self.allowed(rp, u):
                        allowed.append(u)
                    else:
                        skipped[0] += 1
                discovery = "sitemap"
                if not stale and not await self.fetch_batches(s, allowed, seen_docs, done_pages, state):
                    state["stop"] = "sample_exhausted"
                if stale or self._stale(s.site_id):
                    # stale sitemap (diagnosed on regeringen.se / lst.se: real 404s on every route), not a block
                    discovery, state["stop"], state["block_checked"] = "sitemap_stale>bfs", None, True
                    await self.bfs(s, rp, seen_docs, done_pages, skipped, state)
            else:
                discovery = "bfs"
                await self.bfs(s, rp, seen_docs, done_pages, skipped, state)
        except SiteCapReached:
            state["stop"] = "site_credit_cap_250"
        # homepage HTML for the static third-party host pass (not part of the page sample)
        has_home = self.con.execute("SELECT count(*) FROM fetches WHERE site_id=? AND url=? AND body_path IS NOT NULL",
                                    [s.site_id, s.home]).fetchone()[0]
        if has_home:
            home_ok = True
        elif self.allowed(rp, s.home) and not (state["stop"] or "").startswith("blocked"):
            try:
                r = await self.f.get(s.site_id, s.home, "homepage", s.iso2, s.host)
                home_ok = r.ok
                if r.ok:
                    self.f.save_body(s.site_id, r)
            except SiteCapReached:
                home_ok = False
        if s.alias:
            discovery += f">alias:{s.alias}"
        if state["fetched"] == 0 and skipped[0] > 0:
            state["stop"] = "robots_disallow_all"
        self.finish(s, f"{discovery}|robots:{robots_state}", n_sm, state["fetched"], skipped[0], seed,
                    state["stop"], home_ok)
        print(f"[{s.site_id}] {discovery} robots={robots_state} sm_urls={n_sm} fetched={state['fetched']} "
              f"skipped={skipped[0]} stop={state['stop']} credits={self.f.site_spent[s.site_id]:.0f} {time.time()-t0:.0f}s", flush=True)

    def finish(self, s, discovery, n_sm, n_sampled, skipped, seed, stop, home_ok):
        ok, fail, perr = self.con.execute(
            "SELECT count(*) FILTER (ok), count(*) FILTER (NOT ok), count(parse_error) FROM pages WHERE site_id=?",
            [s.site_id]).fetchone()
        modes = {r[0] for r in self.con.execute(
            "SELECT DISTINCT proxy_mode FROM fetches WHERE site_id=? AND http_status=200", [s.site_id]).fetchall()}
        self.con.execute(
            "INSERT OR REPLACE INTO site_status (site_id, discovery, sitemap_urls_found, pages_sampled, pages_ok, "
            "pages_failed, robots_skipped, parse_errors, needed_geo, needed_residential, seed, finished_utc, "
            "stop_reason, site_credits, homepage_ok) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [s.site_id, discovery, n_sm, n_sampled, ok, fail, skipped, perr, "geo" in modes,
             "residential" in modes, seed, datetime.now(timezone.utc).replace(tzinfo=None), stop,
             self.f.site_spent[s.site_id], home_ok])
        self.progress[s.iso2]["sites_done"] += 1
        if ok == 0:
            self.progress[s.iso2]["sites_zero_pages"] += 1


def write_robots_unreachable(con):
    df = con.execute(
        "SELECT s.site_id, s.country_iso2, s.name, s.homepage_url, split_part(st.discovery,'robots:',2) AS robots_state, "
        "st.pages_ok FROM site_status st JOIN sites s USING (site_id) "
        "WHERE st.discovery LIKE '%robots:unavailable%' ORDER BY 1").df()
    df.to_csv(ROOT / "data" / "robots_unreachable.csv", index=False)
    return len(df)


def load_blocked():
    f = ROOT / "data" / "blocked_sites.csv"
    if not f.exists():
        return {}
    import csv
    return {r["site_id"]: r["reason"] for r in csv.DictReader(f.open(encoding="utf-8"))}


async def run(site_ids=None, retry_failed=False, site_conc=60, max_conc=None, direct_first=False):
    con = connect()
    con.execute("CREATE OR REPLACE TABLE sites AS SELECT site_id, country_iso2, level, name, domain, "
                "homepage_url, source, source_url FROM read_csv_auto(?, header=true, all_varchar=true)",
                [str(ROOT / "data" / "sites.csv")])
    rows = con.execute("SELECT * FROM sites ORDER BY site_id").fetchall()
    hosts = defaultdict(int)
    for r in rows:
        hosts[urlsplit(r[5]).hostname.lower().removeprefix("www.")] += 1
    shared = {h for h, n in hosts.items() if n > 1}
    regs = defaultdict(set)
    for r in rows:
        h = urlsplit(r[5]).hostname.lower().removeprefix("www.")
        regs[registrable(h)].add(h)
    shared_regs = {g for g, hs in regs.items() if len(hs) > 1}
    if site_ids:
        rows = [r for r in rows if r[0] in set(site_ids)]
    blocked = load_blocked()
    done = {r[0] for r in con.execute(
        "SELECT site_id FROM site_status" + (" WHERE pages_ok > 0 OR coalesce(stop_reason,'') LIKE 'blocked%'"
                                             if retry_failed else "")).fetchall()}
    todo = [Site(r, shared, shared_regs) for r in rows if r[0] not in done]
    f = Fetcher(con, max_conc=max_conc, direct_first=direct_first)
    c = Crawler(con, f)
    for s in [t for t in todo if t.site_id in blocked]:  # diagnosed as blocked: counted as failures, not fetched
        c.finish(s, "none|robots:not_fetched", 0, 0, 0, site_seed(s.site_id), "blocked: " + blocked[s.site_id], None)
    todo = [t for t in todo if t.site_id not in blocked]
    if retry_failed:  # forget failed pages so they are fetched again
        for s in todo:
            con.execute("DELETE FROM pages WHERE site_id=? AND NOT ok", [s.site_id])
    print(f"sites to crawl: {len(todo)} (skipping {len(rows)-len(todo)}) credits so far {f.spent:.0f} "
          f"/ MAX_CREDITS {f.max_credits}", flush=True)
    sem = asyncio.Semaphore(site_conc)
    halt = []

    async def one(s):
        async with sem:
            if halt:
                return
            try:
                await c.crawl(s)
            except (BudgetExhausted, FatalProxyError) as e:
                if not halt:
                    print(f"HALT {type(e).__name__}: {e}. Site {s.site_id} left unfinished; restart resumes.",
                          flush=True)
                halt.append(e)
            except Exception as e:
                print(f"[{s.site_id}] CRASH {type(e).__name__}: {e}", file=sys.stderr, flush=True)

    async def reporter():
        while True:
            await asyncio.sleep(60)
            line = " ".join(f"{k}:{v['sites_done']}s/{v['pages_ok']}ok/{v['pages_fail']}f"
                            for k, v in sorted(c.progress.items()))
            print(f"PROGRESS {datetime.now():%H:%M} credits={f.spent:.0f} {line}", flush=True)

    rep = asyncio.create_task(reporter())
    await asyncio.gather(*(one(s) for s in todo))
    rep.cancel()
    await f.close()
    print("fetch stats:", dict(f.stats))
    print(f"credits used (project total, estimated): {f.spent:.0f}; robots unreachable sites: "
          f"{write_robots_unreachable(con)}", flush=True)
    con.close()


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--sites")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--retry-failed", action="store_true")
    ap.add_argument("--site-conc", type=int, default=60)
    ap.add_argument("--direct-first", action="store_true",
                    help="try a plain request from this machine first (off by default; needs the user's OK)")
    a = ap.parse_args()
    ids = None
    if a.sites:
        ids = a.sites.split(",")
    elif a.pilot:
        ids = (ROOT / "data" / "pilot_sites.txt").read_text().split()
    elif not a.all:
        sys.exit("give --sites, --pilot or --all")
    asyncio.run(run(ids, a.retry_failed, a.site_conc, direct_first=a.direct_first))
