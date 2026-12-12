"""Stage-1 checks. Prints status codes, detected exit country and credits only; never the key.

  python -m src.probe            # one basic call: status code only
  python -m src.probe --routes   # geo (fr, pl) + residential (pl, at) exit-country check + credit cost
"""
import json, sys
import httpx
from .config import api_key, redact

API = "https://proxy.scrapeops.io/v1/"
IPCHK = "https://ipinfo.io/json"


def basic():
    r = httpx.get(API, params={"api_key": api_key(), "url": "https://example.com/"}, timeout=125)
    print("basic status:", r.status_code)


def routes():
    k = api_key()
    for label, params in [("basic", {}), ("geo=fr", {"country": "fr"}), ("geo=pl", {"country": "pl"})]:
        try:
            r = httpx.get(API, params={"api_key": k, "url": IPCHK, "json_response": "true", **params}, timeout=125)
            j = r.json() if r.status_code == 200 else {}
            body = json.loads(j.get("body", "{}")) if isinstance(j.get("body"), str) else {}
            print(f"{label:12s} status={r.status_code} exit_country={body.get('country')} "
                  f"credits={j.get('sops_api_credits')}")
        except Exception as e:
            print(f"{label:12s} error={redact(type(e).__name__ + ': ' + str(e))[:120]}")
    for cc in ("pl", "at"):
        try:
            with httpx.Client(proxy=f"http://scrapeops.country={cc}:{k}@residential-proxy.scrapeops.io:8181",
                              verify=False, timeout=125) as c:
                r = c.get(IPCHK)
                print(f"resi={cc:8s} status={r.status_code} exit_country={r.json().get('country') if r.status_code == 200 else None}")
        except Exception as e:
            print(f"resi={cc:8s} error={redact(type(e).__name__ + ': ' + str(e))[:120]}")
    try:
        r = httpx.get("https://backend.scrapeops.io/v1/proxy/account-residential/usage",
                      params={"api_key": k}, timeout=30)
        j = r.json() if r.status_code == 200 else {}
        print("residential usage:", r.status_code, {x: j.get(x) for x in j if "credit" in x.lower()})
    except Exception as e:
        print("residential usage error:", type(e).__name__)


if __name__ == "__main__":
    routes() if "--routes" in sys.argv else basic()
