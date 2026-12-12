"""Snapshot ScrapeOps account counters (free endpoints; key never printed).
Appends to data/usage_log.csv: standard Proxy API credits and residential usage units.
Docs: https://scrapeops.io/docs/web-scraping-proxy-api-aggregator/account/usage-endpoint/"""
import csv, httpx
from datetime import datetime, timezone
from .config import api_key
from .db import ROOT

BASE = "https://backend.scrapeops.io/v1/proxy/"


def _get(path):
    try:
        j = httpx.get(BASE + path, params={"api_key": api_key()}, timeout=30).json()
        return j.get("results", j) if isinstance(j, dict) else {}
    except Exception as e:
        return {"error": type(e).__name__}


def snapshot(note=""):
    s, r = _get("account/usage"), _get("account-residential/usage")
    row = {"utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "plan_api_credits": s.get("plan_api_credits"), "used_api_credits": s.get("used_api_credits"),
           "plan_max_concurrency": s.get("plan_max_concurrency"), "plan_renewal_date": s.get("plan_renewal_date"),
           "plan_residential_credits": r.get("plan_residential_credits"),
           "used_residential_credits": r.get("used_residential_credits"), "note": note}
    f = ROOT / "data" / "usage_log2.csv"; new = not f.exists()
    with f.open("a", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(row)); new and w.writeheader(); w.writerow(row)
    return row


if __name__ == "__main__":
    import sys
    row = snapshot(" ".join(sys.argv[1:]))
    if row["plan_api_credits"] is not None and row["used_api_credits"] is not None:
        row["remaining_api_credits"] = row["plan_api_credits"] - row["used_api_credits"]
    print(row)
