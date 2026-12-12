"""DuckDB schema and connection helper. Raw -> clean -> analysis layers."""
import os
from pathlib import Path
import duckdb

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = Path(os.environ.get("OPENDOCS_DB", ROOT / "data" / "opendocs.duckdb"))

SCHEMA = """
-- RAW: one row per HTTP request
CREATE TABLE IF NOT EXISTS fetches (
    fetch_id      BIGINT,
    site_id       VARCHAR,
    url           VARCHAR,
    kind          VARCHAR,   -- robots|sitemap|page|homepage|homepage_render|diag|probe
    fetched_utc   TIMESTAMP,
    proxy_mode    VARCHAR,   -- direct|basic|geo|residential|render
    country       VARCHAR,
    attempt       INTEGER,
    http_status   INTEGER,   -- target status as reported (sops-final-status-code or proxy status)
    proxy_status  INTEGER,
    bytes         BIGINT,
    content_type  VARCHAR,
    credits       DOUBLE,    -- estimated standard credits (see Fetcher.credits_for)
    elapsed_ms    INTEGER,
    error         VARCHAR,
    body_path     VARCHAR    -- compressed HTML under data/raw/
);

-- CLEAN
CREATE TABLE IF NOT EXISTS sites (
    site_id VARCHAR PRIMARY KEY, country_iso2 VARCHAR, level VARCHAR, name VARCHAR,
    domain VARCHAR, homepage_url VARCHAR, source VARCHAR, source_url VARCHAR
);
CREATE TABLE IF NOT EXISTS site_status (
    site_id VARCHAR PRIMARY KEY, discovery VARCHAR,          -- sitemap|bfs|none
    sitemap_urls_found INTEGER, pages_sampled INTEGER, pages_ok INTEGER,
    pages_failed INTEGER, robots_skipped INTEGER, parse_errors INTEGER,
    needed_geo BOOLEAN, needed_residential BOOLEAN, seed BIGINT, finished_utc TIMESTAMP
);
CREATE TABLE IF NOT EXISTS pages (
    site_id VARCHAR, page_url VARCHAR, http_status INTEGER, ok BOOLEAN,
    n_links INTEGER, n_doc_links INTEGER, parse_error VARCHAR,
    PRIMARY KEY (site_id, page_url)
);
CREATE TABLE IF NOT EXISTS doc_links (
    site_id VARCHAR, page_url VARCHAR, link_url VARCHAR, link_norm VARCHAR,
    ext VARCHAR, format_group VARCHAR, source VARCHAR,  -- source: page|sitemap
    anchor_ext VARCHAR  -- ext hinted by anchor markup (download attr, type, filename in text); NOT used in primary metrics
);
CREATE TABLE IF NOT EXISTS unknown_checks (
    link_url VARCHAR, site_id VARCHAR, http_status INTEGER, content_type VARCHAR,
    content_disposition VARCHAR, inferred_group VARCHAR
);
CREATE TABLE IF NOT EXISTS homepage_hosts (
    site_id VARCHAR, host VARCHAR, registrable VARCHAR, resource_type VARCHAR,
    third_party BOOLEAN, provider VARCHAR, provider_hq VARCHAR,
    method VARCHAR  -- static (plain homepage HTML) | rendered (JS-rendered sample)
);
"""


def connect(read_only: bool = False):
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(DB_PATH), read_only=read_only)
    if not read_only:
        con.execute(SCHEMA)
        for col, typ in (("stop_reason", "VARCHAR"), ("site_credits", "DOUBLE"), ("homepage_ok", "BOOLEAN")):
            con.execute(f"ALTER TABLE site_status ADD COLUMN IF NOT EXISTS {col} {typ}")
        con.execute("ALTER TABLE homepage_hosts ADD COLUMN IF NOT EXISTS method VARCHAR")
    return con


if __name__ == "__main__":
    c = connect()
    print([r[0] for r in c.execute("SHOW TABLES").fetchall()])
