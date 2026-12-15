"""Why each site's crawl stopped. Needs data/opendocs.duckdb from your own crawl.

Run from the project root: python scripts/stop_reasons.py"""
import duckdb
c = duckdb.connect("data/opendocs.duckdb", read_only=True)
print(c.sql("""SELECT CASE WHEN stop_reason LIKE 'blocked%' THEN 'blocked (>70% of first 20 failed)'
                    WHEN stop_reason IS NULL THEN 'pilot rules (200 pages)' ELSE stop_reason END AS stop_reason,
   count(*) AS sites FROM site_status GROUP BY 1 ORDER BY 2 DESC""").df().to_string(index=False), "\n")
print(c.sql("""SELECT split_part(discovery,'|',1) AS discovery, split_part(discovery,'|',2) AS robots, count(*) AS sites
 FROM site_status GROUP BY ALL ORDER BY 3 DESC LIMIT 8""").df().to_string(index=False), "\n")
