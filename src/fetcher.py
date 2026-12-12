"""ScrapeOps fetch layer: escalation basic -> geo -> residential, global + per-domain caps,
retries with backoff, and one `fetches` row per HTTP attempt. Never logs the API key."""
import asyncio, gzip, hashlib, random, time
from collections import defaultdict
from datetime import datetime, timezone
from urllib.parse import urlencode

import os

import httpx

from .config import api_key, concurrency, max_credits, redact
from .db import ROOT

PROXY_API = "https://proxy.scrapeops.io/v1/"
RESI_HOST = "residential-proxy.scrapeops.io:8181"
# Docs list only fr/de/it/es, but a probe on 2026-12-10 (api.country.is) showed in-country exits for
# 25 of 27 EU codes at 1 credit. LU fell back to a US exit, so LU goes straight to residential.
GEO_STANDARD_EU = {"at", "be", "bg", "hr", "cy", "cz", "dk", "ee", "fi", "fr", "de", "gr", "hu", "ie",
                   "it", "lv", "lt", "mt", "nl", "pl", "pt", "ro", "sk", "si", "es", "se"}
# a "block": target or proxy refused / gateway failed. 500 handled separately (ScrapeOps gave up).
BLOCK_STATUS = {401, 403, 407, 408, 425, 429, 451, 502, 503, 504, 520, 521, 522, 523, 524}
UNBILLED = {400, 401, 403, 429, 500}
RESI_FIRST = {"lu"}
SITE_CAP = 250
# Proxy API: 200/404 are billed; 400/401/403/429/500 are ScrapeOps errors, not billed (docs).
TIMEOUT = 125.0  # ScrapeOps retries internally for up to 2 min
PER_DOMAIN = 3
RAW = ROOT / "data" / "raw"


class FatalProxyError(RuntimeError):
    pass


class BudgetExhausted(RuntimeError):
    pass


class SiteCapReached(RuntimeError):
    pass


def cc_for(iso2: str) -> str:
    return iso2.lower()  # GR -> gr (ISO), used by ScrapeOps


class Result:
    __slots__ = ("url", "status", "body", "ctype", "mode", "error", "headers", "fid")

    def __init__(self, url, status=None, body=b"", ctype="", mode="", error=None, headers=None):
        self.url, self.status, self.body, self.ctype = url, status, body, ctype
        self.mode, self.error, self.headers = mode, error, headers or {}
        self.fid = None

    @property
    def ok(self):
        return self.status == 200 and self.error is None


class Fetcher:
    def __init__(self, con, max_conc: int | None = None, allow_residential=True, direct_first=False,
                 site_cap=SITE_CAP):
        self.con = con
        # OPENDOCS_DIRECT=1: dev-only mode, plain requests without proxy (no credits); never used for data
        self.direct = os.environ.get("OPENDOCS_DIRECT") == "1"
        self.key = None if self.direct else api_key()
        self.sem = asyncio.Semaphore(max_conc or concurrency())
        self.dom_sem = defaultdict(lambda: asyncio.Semaphore(PER_DOMAIN))
        self.allow_residential = allow_residential
        self.client = httpx.AsyncClient(timeout=TIMEOUT, follow_redirects=True,
                                        limits=httpx.Limits(max_connections=max_conc or concurrency()))
        self._resi = {}
        self.fid = (con.execute("SELECT coalesce(max(fetch_id),0) FROM fetches").fetchone()[0])
        # per-site learned mode, so we don't pay for doomed basic attempts on every page
        self.site_mode: dict[str, str] = {}
        self.stats = defaultdict(int)
        self.direct_first = direct_first
        self.site_cap = site_cap
        self.max_credits = max_credits()
        # credits: back-fill older rows with the same rule, then keep a running total
        for m in ("basic", "geo", "render"):
            self.con.execute(f"UPDATE fetches SET credits = CASE WHEN proxy_status IS NULL OR proxy_status IN "
                             f"({','.join(map(str, UNBILLED))}) THEN 0 ELSE {10 if m == 'render' else 1} END "
                             f"WHERE credits IS NULL AND proxy_mode = '{m}'")
        self.con.execute("UPDATE fetches SET credits = 0 WHERE credits IS NULL")
        self.spent = float(con.execute("SELECT coalesce(sum(credits),0) FROM fetches").fetchone()[0])
        self.site_spent = defaultdict(float, {k: float(v) for k, v in con.execute(
            "SELECT site_id, sum(credits) FROM fetches GROUP BY 1").fetchall()})
        self.direct_client = httpx.AsyncClient(timeout=30.0, follow_redirects=True, headers={
            "User-Agent": "Mozilla/5.0 (compatible; OpenDocsEuropeIndex/0.1; research crawler)"})

    def _resi_client(self, cc):
        if cc not in self._resi:
            proxy = f"http://scrapeops.country={cc}:{self.key}@{RESI_HOST}"
            self._resi[cc] = httpx.AsyncClient(proxy=proxy, timeout=TIMEOUT, follow_redirects=True,
                                               verify=False)
        return self._resi[cc]

    async def close(self):
        await self.client.aclose()
        await self.direct_client.aclose()
        for c in self._resi.values():
            await c.aclose()

    def _log(self, site_id, url, kind, mode, cc, attempt, r: Result, elapsed, body_path=None):
        self.fid += 1
        h = {k.lower(): v for k, v in r.headers.items()}
        credits = self.credits_for(mode, r.status)
        self.spent += credits
        self.site_spent[site_id] += credits
        final = h.get("sops-final-status-code")
        self.con.execute(
            "INSERT INTO fetches VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [self.fid, site_id, url, kind, datetime.now(timezone.utc).replace(tzinfo=None), mode, cc,
             attempt, int(final) if final and final.isdigit() else r.status, r.status,
             len(r.body or b""), r.ctype[:100] if r.ctype else None, credits, int(elapsed * 1000),
             redact(r.error)[:300] if r.error else None, body_path])
        self.stats[f"{mode}:{r.status or 'err'}"] += 1
        r.fid = self.fid

    async def _one(self, url, mode, cc, render=False) -> Result:
        try:
            if self.direct:
                resp = await self.client.get(url, headers={"User-Agent": "Mozilla/5.0 (OpenDocsEuropeIndex dev test)"})
            elif mode == "direct":
                resp = await self.direct_client.get(url)
            elif mode == "residential":
                resp = await self._resi_client(cc).get(url)
            else:
                p = {"api_key": self.key, "url": url}
                if mode == "geo":
                    p["country"] = cc
                if render or mode == "render":
                    p["render_js"] = "true"
                resp = await self.client.get(PROXY_API + "?" + urlencode(p))
            return Result(url, resp.status_code, resp.content, resp.headers.get("content-type", ""),
                          mode, None, dict(resp.headers))
        except Exception as e:  # timeouts, connection errors
            return Result(url, None, b"", "", mode, f"{type(e).__name__}: {e}"[:300])

    def _ladder(self, site_id, cc):
        if cc in RESI_FIRST and self.allow_residential:
            ladder = ["residential"]  # standard geo route exits outside the country (probe 2026-12-10)
        else:
            geo_ok = cc in GEO_STANDARD_EU
            ladder = ["basic"] + (["geo"] if geo_ok else []) + (["residential"] if self.allow_residential else [])
        if self.direct_first:
            ladder = ["direct"] + ladder
        learned = self.site_mode.get(site_id)
        if learned in ladder:
            ladder = ladder[ladder.index(learned):]
        return ladder

    # ---------- credit accounting ----------
    @staticmethod
    def credits_for(mode, status):
        """Standard Proxy API credits, conservative reading of the docs: ScrapeOps errors
        (400/401/403/429/500) and timeouts are free; any other answer counts. Basic/geo = 1, render = 10.
        Residential is billed by bandwidth from a separate pool; direct is free."""
        if mode in ("residential", "direct") or status is None or status in UNBILLED:
            return 0.0
        return 10.0 if mode == "render" else 1.0

    def _check_budget(self, site_id, kind):
        if self.spent >= self.max_credits:
            raise BudgetExhausted(f"running total {self.spent:.0f} >= MAX_CREDITS {self.max_credits}")
        if self.site_cap and kind in ("page", "sitemap") and self.site_spent[site_id] >= self.site_cap:
            raise SiteCapReached(f"site credits {self.site_spent[site_id]:.0f} >= {self.site_cap}")

    async def get(self, site_id, url, kind, iso2, domain, render=False) -> Result:
        """One retry (timeouts / connection errors only), then escalate the route once.
        500 and blocks escalate at once; 404 and other target answers are returned as they are.
        robots.txt: up to 3 retries with backoff, the last one on a higher route."""
        cc = cc_for(iso2)
        if render:
            ladder = ["render"]
        elif self.direct:
            ladder = ["basic"]
        else:
            ladder = self._ladder(site_id, cc)
        robots = kind == "robots"
        i, attempt, same_retries, escalated, n429 = 0, 0, 0, False, 0
        last = None
        async with self.dom_sem[domain]:
            while True:
                self._check_budget(site_id, kind)
                mode = ladder[i]
                attempt += 1
                async with self.sem:
                    t0 = time.monotonic()
                    r = await self._one(url, mode, cc, render)
                    el = time.monotonic() - t0
                r.mode = mode
                self._log(site_id, url, kind, mode, cc if mode not in ("basic", "render", "direct") else None,
                          attempt, r, el)
                last = r
                if r.ok:
                    if not render:
                        self.site_mode[site_id] = mode
                    return r
                if mode in ("basic", "geo", "render") and r.status == 401:
                    raise FatalProxyError("ScrapeOps returned 401 (credits exhausted or key invalid)")
                if mode in ("basic", "geo", "render") and r.status == 429 and n429 < 3:
                    n429 += 1  # over plan concurrency: not billed, back off on the same route
                    await asyncio.sleep(min(2 ** n429 + random.random() * 3, 20))
                    continue
                failed = r.status is None or r.status == 500 or r.status in BLOCK_STATUS
                if not failed:
                    return r  # 404 and other real target answers: never retried
                can_escalate = not escalated and i + 1 < len(ladder)
                if robots:
                    if same_retries < 2:
                        same_retries += 1
                        await asyncio.sleep(2 * 3 ** same_retries + random.random())
                        continue
                    if can_escalate:
                        escalated, i = True, i + 1
                        continue
                    return r
                if r.status is None and same_retries < 1:
                    same_retries += 1
                    await asyncio.sleep(2 + random.random())
                    continue
                if can_escalate:
                    escalated, i = True, i + 1
                    continue
                return last

    def save_body(self, site_id, r: "Result") -> str:
        path = self._write(site_id, r.url, r.body)
        self.con.execute("UPDATE fetches SET body_path=? WHERE fetch_id=?", [path, r.fid])
        return path

    @staticmethod
    def _write(site_id, url, body: bytes) -> str:
        d = RAW / site_id
        d.mkdir(parents=True, exist_ok=True)
        name = hashlib.sha1(url.encode()).hexdigest()[:20] + ".html.gz"
        (d / name).write_bytes(gzip.compress(body, 6))
        return f"data/raw/{site_id}/{name}"
