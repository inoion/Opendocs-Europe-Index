"""Request outcomes per proxy route. Needs data/opendocs.duckdb from your own crawl.

Run from the project root: python scripts/fetch_log.py"""
import duckdb
c = duckdb.connect("data/opendocs.duckdb", read_only=True)
print(c.sql("""SELECT proxy_mode AS route, count(*) AS requests,
   count(*) FILTER (WHERE proxy_status=200) AS ok_200,
   count(*) FILTER (WHERE proxy_status=404) AS not_found,
   count(*) FILTER (WHERE proxy_status=500) AS proxy_500,
   count(*) FILTER (WHERE proxy_status=429) AS our_limit_429,
   count(*) FILTER (WHERE proxy_status NOT IN (200,404,429,500)) AS other_status,
   count(*) FILTER (WHERE error IS NOT NULL) AS net_errors,
   (quantile_cont(elapsed_ms,0.5) FILTER (WHERE proxy_status=200)/1000)::DECIMAL(5,1) AS median_s
 FROM fetches WHERE proxy_mode IN ('basic','geo','residential')
 GROUP BY 1 ORDER BY 2 DESC""").df().to_string(index=False), "\n")
print(c.sql("""SELECT split_part(error, ':', 1) AS network_error, count(*) AS n
 FROM fetches WHERE error IS NOT NULL GROUP BY 1 ORDER BY 2 DESC""").df().to_string(index=False), "\n")
