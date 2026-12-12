"""Loads secrets from .env. Never print the key."""
import os
from dotenv import load_dotenv
from .db import ROOT

load_dotenv(ROOT / ".env")


def api_key() -> str:
    k = os.environ.get("SCRAPEOPS_API_KEY", "").strip()
    if not k:
        raise SystemExit("SCRAPEOPS_API_KEY missing: copy .env.example to .env and fill it in.")
    return k


def concurrency() -> int:
    return int(os.environ.get("CONCURRENCY", "200"))


def redact(s: str) -> str:
    """Strip the API key from any string before it is logged or stored."""
    k = os.environ.get("SCRAPEOPS_API_KEY", "")
    return s.replace(k, "***") if k else s


def max_credits() -> int:
    """Hard stop for standard Proxy API credits spent by this project (running total in DB)."""
    return int(os.environ.get("MAX_CREDITS", "90000"))
