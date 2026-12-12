"""Build data/sites.csv from Wikidata (official website P856).

Tiers per country (targets): national ~15, regional ~10, city ~12  => ~37.
Raw query results are cached in data/wikidata_cache/ so reruns are deterministic.
"""
import csv, json, socket, sys, time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import requests, tldextract

from .db import ROOT

EU = {"AT": "Q40", "BE": "Q31", "BG": "Q219", "HR": "Q224", "CY": "Q229", "CZ": "Q213",
      "DK": "Q35", "EE": "Q191", "FI": "Q33", "FR": "Q142", "DE": "Q183", "GR": "Q41",
      "HU": "Q28", "IE": "Q27", "IT": "Q38", "LV": "Q211", "LT": "Q37", "LU": "Q32",
      "MT": "Q233", "NL": "Q55", "PL": "Q36", "PT": "Q45", "RO": "Q218", "SK": "Q214",
      "SI": "Q215", "ES": "Q29", "SE": "Q34"}
TARGET = {"national": 15, "regional": 10, "city": 12}
CACHE = ROOT / "data" / "wikidata_cache"
UA = "OpenDocsEuropeIndex/0.1 (research crawler; python-requests)"
WDQS = "https://query.wikidata.org/sparql"

SUB = json.loads((CACHE / "_subclasses.json").read_text()) if (CACHE / "_subclasses.json").exists() else {}
_CITY_T = set(SUB.get("Q515", []) + SUB.get("Q15284", []) + SUB.get("Q1549591", []) + SUB.get("Q5119", []))
MINISTRY_T = set(SUB.get("Q192350", [])) - _CITY_T
# National bodies: ministry + government-agency subclasses, minus settlement and embassy classes.
NAT_T = (set(SUB.get("Q192350", [])) | set(SUB.get("Q327333_d2", []))) - _CITY_T - set(SUB.get("Q3917681", []))
_vals = lambda ids: " ".join("wd:" + i for i in sorted(ids))

Q_NATIONAL = """
SELECT DISTINCT ?item ?itemLabel ?site ?links ?t WHERE {
  VALUES ?t { %(types)s }
  ?item wdt:P31 ?t . ?item wdt:P17 wd:%(q)s . ?item wdt:P856 ?site . ?item wikibase:sitelinks ?links .
  FILTER NOT EXISTS { ?item wdt:P576 ?e }
  FILTER NOT EXISTS { ?item wdt:P1082 ?p }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,%(lang)s". }
} ORDER BY DESC(?links) LIMIT 300
"""
# Fallback with fixed join order (country first) for small countries where the planner times out.
Q_NATIONAL_FB = """
SELECT ?item (SAMPLE(?lbl) AS ?itemLabel) (SAMPLE(?s) AS ?site) (SAMPLE(?l) AS ?links)
       (GROUP_CONCAT(DISTINCT STRAFTER(STR(?t), "entity/")) AS ?types) WHERE {
  ?item wdt:P17 wd:%(q)s ; wdt:P856 ?s ; wdt:P31 ?t ; wikibase:sitelinks ?l .
  FILTER NOT EXISTS { ?item wdt:P1082 ?p }
  FILTER NOT EXISTS { ?item wdt:P576 ?e }
  OPTIONAL { ?item rdfs:label ?lbl FILTER(LANG(?lbl) = "en") }
} GROUP BY ?item
"""
Q_REGIONAL = """
SELECT DISTINCT ?item ?itemLabel ?site ?pop WHERE {
  wd:%(q)s p:P150 ?st . ?st ps:P150 ?item .
  FILTER NOT EXISTS { ?st pq:P582 ?e }
  FILTER NOT EXISTS { ?item wdt:P576 ?d }
  ?item wdt:P856 ?site .
  OPTIONAL { ?item wdt:P1082 ?pop }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,%(lang)s". }
} ORDER BY DESC(?pop)
"""
Q_REGIONAL2 = """
SELECT DISTINCT ?item ?itemLabel ?site ?pop WHERE {
  wd:%(q)s wdt:P150 ?r1 . ?r1 wdt:P150 ?item .
  FILTER NOT EXISTS { ?item wdt:P576 ?d }
  ?item wdt:P856 ?site .
  OPTIONAL { ?item wdt:P1082 ?pop }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,%(lang)s". }
} ORDER BY DESC(?pop) LIMIT 60
"""
Q_CITY = """
SELECT ?item ?itemLabel ?site ?pop (GROUP_CONCAT(DISTINCT STRAFTER(STR(?t), "entity/")) AS ?types) WHERE {
  ?item wdt:P17 wd:%(q)s ; wdt:P1082 ?pop ; wdt:P856 ?site ; wdt:P31 ?t .
  FILTER(?pop > 10000)
  FILTER NOT EXISTS { ?item wdt:P576 ?d }
  SERVICE wikibase:label { bd:serviceParam wikibase:language "en,%(lang)s". }
} GROUP BY ?item ?itemLabel ?site ?pop ORDER BY DESC(?pop) LIMIT 400
"""
LANG = {"AT": "de", "BE": "nl", "BG": "bg", "HR": "hr", "CY": "el", "CZ": "cs", "DK": "da",
        "EE": "et", "FI": "fi", "FR": "fr", "DE": "de", "GR": "el", "HU": "hu", "IE": "en",
        "IT": "it", "LV": "lv", "LT": "lt", "LU": "fr", "MT": "mt", "NL": "nl", "PL": "pl",
        "PT": "pt", "RO": "ro", "SK": "sk", "SI": "sl", "ES": "es", "SE": "sv"}

# Hosts that are not a government's own site (social, wiki, generic platforms).
BAD_REG = {"facebook.com", "twitter.com", "x.com", "wikipedia.org", "youtube.com", "linkedin.com",
           "instagram.com", "google.com", "europa.eu", "wikidata.org", "blogspot.com",
           "wordpress.com", "github.io", "archive.org"}


def sparql(name: str, query: str):
    CACHE.mkdir(parents=True, exist_ok=True)
    f = CACHE / f"{name}.json"
    if f.exists():
        return json.loads(f.read_text("utf-8"))
    for attempt in range(4):
        try:
            r = requests.post(WDQS, data={"query": query, "format": "json"},
                              headers={"User-Agent": UA}, timeout=120)
            if r.status_code == 200:
                rows = [{k: v["value"] for k, v in b.items()} for b in r.json()["results"]["bindings"]]
                f.write_text(json.dumps(rows, ensure_ascii=False), "utf-8")
                return rows
            print(f"  {name}: HTTP {r.status_code}", file=sys.stderr)
        except Exception as e:
            print(f"  {name}: {type(e).__name__}", file=sys.stderr)
        time.sleep(5 * (attempt + 1))
    return []


def norm_home(url: str):
    url = url.strip()
    if not url.lower().startswith(("http://", "https://")):
        url = "https://" + url
    p = urlsplit(url)
    host = (p.hostname or "").lower().rstrip(".")
    if not host:
        return None, None, None
    path = p.path or "/"
    home = urlunsplit((p.scheme.lower(), host, path, p.query, ""))
    ext = tldextract.extract(host)
    reg = f"{ext.domain}.{ext.suffix}" if ext.suffix else host
    return home, host, reg


CCTLD = {iso: iso.lower() for iso in EU}
CCTLD["GR"] = "gr"
GENERIC = {"org", "com", "net", "info", "eu", "gov", "edu"}
FOREIGN_GENERIC = {"usembassy.gov", "state.gov"}


def tld_ok(reg: str, iso: str) -> bool:
    """Keep the country's own ccTLD (incl. second-level like gov.mt) or a generic TLD."""
    if reg in FOREIGN_GENERIC:
        return False
    last = reg.rsplit(".", 1)[-1]
    return last == CCTLD[iso] or (last in GENERIC and last not in {"gov", "edu"})


LANG_SEGS = {"en", "de", "fr", "nl", "it", "es", "pt", "pl", "cs", "sk", "sl", "hr", "hu", "ro", "bg",
             "el", "fi", "sv", "da", "et", "lv", "lt", "mt", "ga", "lb", "home", "index", "web", "portal",
             "start", "startseite", "inicio", "accueil", "fr-fr", "en-us", "en-gb", "de-de"}


def site_key(home, host):
    """Dedup key: host, plus up to two path segments when the homepage is a sub-site
    (e.g. www.gov.pl/web/finanse). Language/landing segments are ignored."""
    segs = [x for x in urlsplit(home).path.split("/") if x]
    if segs and "." in segs[-1]:
        segs = segs[:-1]  # drop filename (index.html, rathaus.html)
    segs = [x for x in segs[:2] if x.lower() not in LANG_SEGS]
    return host.removeprefix("www.") + ("/" + "/".join(segs) if segs else "")


def resolves(host: str) -> bool:
    try:
        socket.getaddrinfo(host, 443)
        return True
    except Exception:
        try:
            socket.getaddrinfo("www." + host if not host.startswith("www.") else host[4:], 443)
            return True
        except Exception:
            return False


def main():
    rows, seen_host, seen_qid = [], set(), set()
    for iso, q in EU.items():
        args = {"q": q, "lang": LANG[iso], "types": _vals(NAT_T)}
        nat = sparql(f"{iso}_national", Q_NATIONAL % args)
        if not nat:  # small countries: planner times out; filter types locally instead
            nat = []
            for r in sparql(f"{iso}_national_fb", Q_NATIONAL_FB % args):
                hit = [t for t in r.get("types", "").split() if t in NAT_T]
                if hit:
                    r["t"] = "http://www.wikidata.org/entity/" + (next((t for t in hit if t in MINISTRY_T), hit[0]))
                    nat.append(r)
        # ministries first, then other national bodies by Wikidata sitelinks
        nat.sort(key=lambda r: (r["t"].rsplit("/", 1)[-1] not in MINISTRY_T, -int(r.get("links", 0))))
        args["types"] = _vals(_CITY_T)
        tiers = {
            "national": nat,
            "regional": sparql(f"{iso}_regional", Q_REGIONAL % args),
            "city": [r for r in sparql(f"{iso}_city", Q_CITY % args)
                     if set(r.get("types", "").split()) & _CITY_T],
        }
        if len(tiers["regional"]) < TARGET["regional"]:
            tiers["regional"] += sparql(f"{iso}_regional2", Q_REGIONAL2 % args)
        for level, res in tiers.items():
            n = 0
            for r in res:
                if n >= TARGET[level] * 2:  # keep spares; trimmed after DNS check
                    break
                home, host, reg = norm_home(r["site"])
                if not home or reg in BAD_REG or not tld_ok(reg, iso):
                    continue
                key = site_key(home, host)
                qid = r["item"].rsplit("/", 1)[-1]
                if key in seen_host or qid in seen_qid:
                    continue
                seen_host.add(key)
                seen_qid.add(qid)
                rows.append({"country_iso2": iso, "level": level, "name": r.get("itemLabel", qid),
                             "domain": reg, "host": host, "homepage_url": home,
                             "source": f"wikidata:{qid}:P856",
                             "source_url": f"https://www.wikidata.org/wiki/{qid}"})
                n += 1
        print(iso, {k: len(v) for k, v in tiers.items()})

    # Drop dead domains (no DNS)
    with ThreadPoolExecutor(64) as ex:
        alive = list(ex.map(lambda r: resolves(r["host"]), rows))
    dead = [r for r, a in zip(rows, alive) if not a]
    rows = [r for r, a in zip(rows, alive) if a]

    # Trim to targets per tier, then top up the shortfall from other tiers' spares.
    final = []
    for iso in EU:
        cr = [r for r in rows if r["country_iso2"] == iso]
        chosen = []
        for lvl, t in TARGET.items():
            chosen += [r for r in cr if r["level"] == lvl][:t]
        short = sum(TARGET.values()) - len(chosen)
        if short > 0:
            spares = [r for r in cr if r not in chosen]
            chosen += spares[:short]
        final += chosen

    out = ROOT / "data" / "sites.csv"
    cols = ["site_id", "country_iso2", "level", "name", "domain", "homepage_url", "source", "source_url"]
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        for i, r in enumerate(final, 1):
            r["site_id"] = f"{r['country_iso2']}{i:04d}"
            w.writerow(r)
    with (ROOT / "data" / "sites_dropped_dns.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols[1:], extrasaction="ignore")
        w.writeheader()
        w.writerows(dead)
    print(f"sites={len(final)} dropped_dns={len(dead)}")


if __name__ == "__main__":
    main()
