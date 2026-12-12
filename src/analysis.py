"""Analysis layer: site_metrics -> country_metrics -> country_vs_policy, CSV exports and PNG charts.

Metric rules (do not change without sign-off):
  * PDF never enters the editable denominator. editable = ODF + OOXML + legacy (URL-classified only).
  * A: per-country mean over sites of ODF/(editable)            (sites with >=1 editable link)
  * B: per-country share of sites with >=1 ODF link             (sites with >=1 document link)
  * C: per-country mean of OOXML and legacy shares (editable denominator); PDF share of all
       known-format document links (sites with >=1 document link)
  * Sites with zero pages or zero document links are excluded from shares and counted.
  * Anchor-hinted links (anchor_ext): extensionless links whose markup declares a type. They enter the
    primary metric ("extension or declared type") only if the seeded HEAD check in data/anchor_check.json
    found >= 95% of declared types matching the real content type; otherwise primary = extension only.
    Both versions are always exported (*_strict and *_anchor columns).
"""
import json

import pandas as pd

from .db import ROOT, connect

OUT = ROOT / "outputs"
LOW_CONF = 15
EDIT = ("ODF", "OOXML", "legacy")
# not EU-27 national/regional/local government: Uppsala University, International Court of Justice,
# three Northern Cyprus municipalities. Rows kept; flagged in_scope = false.
OUT_OF_SCOPE = ("SE0973", "NL0716", "CY0175", "CY0176", "CY0177")


def anchor_promoted():
    f = ROOT / "data" / "anchor_check.json"
    return bool(json.loads(f.read_text()).get("promoted")) if f.exists() else False


def build(con):
    P = anchor_promoted()
    k = "1" if P else "0"
    con.execute("""
    CREATE OR REPLACE TABLE site_metrics AS
    WITH d AS (
      SELECT site_id,
        count(*) FILTER (format_group='ODF') d_odf, count(*) FILTER (format_group='OOXML') d_ooxml,
        count(*) FILTER (format_group='legacy') d_legacy, count(*) FILTER (format_group='PDF') d_pdf,
        count(*) FILTER (format_group='other') d_other, count(*) FILTER (format_group='unknown') d_unknown,
        count(*) FILTER (format_group='unknown' AND anchor_ext IN ('odt','ods','odp')) d_a_odf,
        count(*) FILTER (format_group='unknown' AND anchor_ext IN ('docx','xlsx','pptx')) d_a_ooxml,
        count(*) FILTER (format_group='unknown' AND anchor_ext IN ('doc','xls','ppt')) d_a_legacy,
        count(*) FILTER (source='sitemap') d_from_sitemap
      FROM doc_links GROUP BY site_id)
    SELECT s.site_id, s.country_iso2, s.level, s.name, s.domain, s.homepage_url,
      coalesce(st.pages_ok,0) pages_ok, coalesce(st.pages_failed,0) pages_failed,
      coalesce(st.robots_skipped,0) robots_skipped, coalesce(st.parse_errors,0) parse_errors,
      st.discovery, st.stop_reason, st.site_credits, st.needed_geo, st.needed_residential,
      coalesce(d_odf,0) odf_strict, coalesce(d_ooxml,0) ooxml_strict, coalesce(d_legacy,0) legacy_strict,
      coalesce(d_a_odf,0) a_odf, coalesce(d_a_ooxml,0) a_ooxml, coalesce(d_a_legacy,0) a_legacy,
      odf_strict + %(k)s*a_odf odf, ooxml_strict + %(k)s*a_ooxml ooxml, legacy_strict + %(k)s*a_legacy legacy,
      coalesce(d_pdf,0) pdf, coalesce(d_other,0) other,
      coalesce(d_unknown,0) - %(k)s*(a_odf+a_ooxml+a_legacy) unknown, coalesce(d_from_sitemap,0) from_sitemap,
      odf + ooxml + legacy editable,
      odf_strict + ooxml_strict + legacy_strict editable_strict,
      editable_strict + a_odf + a_ooxml + a_legacy editable_anchor,
      editable + pdf + other known_docs,
      odf / nullif(editable,0) odf_share, ooxml / nullif(editable,0) ooxml_share,
      legacy / nullif(editable,0) legacy_share, pdf / nullif(known_docs,0) pdf_share,
      unknown / nullif(known_docs + unknown,0) unknown_share,
      odf_strict / nullif(editable_strict,0) odf_share_strict,
      (odf_strict + a_odf) / nullif(editable_anchor,0) odf_share_anchor,
      CASE WHEN st.site_id IS NULL THEN 'not_crawled'
           WHEN coalesce(st.pages_ok,0)=0 AND coalesce(st.stop_reason,'') LIKE 'blocked%%' THEN 'zero_pages_blocked'
           WHEN coalesce(st.pages_ok,0)=0 AND (coalesce(st.stop_reason,'')='robots_disallow_all'
                OR st.discovery LIKE '%%robots:unavailable%%') THEN 'zero_pages_robots'
           WHEN coalesce(st.pages_ok,0)=0 THEN 'zero_pages_failed'
           WHEN known_docs=0 THEN 'no_documents_seen'
           WHEN editable=0 THEN 'no_editable_docs'
           ELSE 'usable' END AS status
    FROM sites s LEFT JOIN site_status st USING(site_id) LEFT JOIN d USING(site_id)
    """ % {"k": k})
    con.execute("""
    CREATE OR REPLACE TABLE country_metrics AS
    SELECT country_iso2,
      count(*) sites_total,
      count(*) FILTER (status LIKE 'zero_pages%%') sites_zero_pages,
      count(*) FILTER (status='zero_pages_robots') sites_zero_pages_robots,
      count(*) FILTER (status='zero_pages_blocked') sites_zero_pages_blocked,
      count(*) FILTER (status='no_documents_seen') sites_no_docs,
      count(*) FILTER (known_docs>0) sites_with_docs,
      count(*) FILTER (editable>0) sites_with_editable,
      sum(pages_ok) pages_ok, sum(editable) editable_docs, sum(known_docs) known_docs, sum(unknown) unknown_docs,
      avg(odf_share) FILTER (editable>0) A_odf_share,
      avg(CASE WHEN odf>0 THEN 1.0 ELSE 0 END) FILTER (known_docs>0) B_sites_with_odf,
      avg(ooxml_share) FILTER (editable>0) C_ooxml_share,
      avg(legacy_share) FILTER (editable>0) C_legacy_share,
      avg(pdf_share) FILTER (known_docs>0) C_pdf_share,
      sum(odf) / nullif(sum(editable),0) doclevel_odf_share,
      sum(ooxml) / nullif(sum(editable),0) doclevel_ooxml_share,
      sum(legacy) / nullif(sum(editable),0) doclevel_legacy_share,
      sum(pdf) / nullif(sum(known_docs),0) doclevel_pdf_share,
      sum(unknown) / nullif(sum(known_docs)+sum(unknown),0) unknown_share,
      avg(odf_share_strict) FILTER (editable_strict>0) A_odf_share_strict,
      count(*) FILTER (editable_strict>0) sites_with_editable_strict,
      avg(odf_share_anchor) FILTER (editable_anchor>0) A_odf_share_anchor,
      count(*) FILTER (editable_anchor>0) sites_with_editable_anchor,
      avg(CASE WHEN odf_strict+a_odf>0 THEN 1.0 ELSE 0 END) FILTER (known_docs>0 OR a_odf+a_ooxml+a_legacy>0) B_sites_with_odf_anchor,
      sum(odf_strict) / nullif(sum(editable_strict),0) doclevel_odf_share_strict,
      sum(odf_strict+a_odf) / nullif(sum(editable_anchor),0) doclevel_odf_share_anchor,
      count(*) FILTER (editable>0) < %d low_confidence,
      count(*) FILTER (odf>0) odf_sites,
      avg(odf_share) FILTER (editable>=5) A_odf_share_min5,
      count(*) FILTER (editable>=5) sites_min5
    FROM site_metrics GROUP BY country_iso2
    """ % LOW_CONF)
    con.execute("""ALTER TABLE country_metrics ADD COLUMN one_site BOOLEAN""")
    con.execute("""UPDATE country_metrics SET one_site = (odf_sites = 1)""")
    con.execute("""ALTER TABLE country_metrics ADD COLUMN site_vs_pooled_gap_pts DOUBLE""")
    con.execute("""UPDATE country_metrics SET site_vs_pooled_gap_pts = round((A_odf_share - doclevel_odf_share) * 100, 2)""")
    con.execute("""ALTER TABLE country_metrics ADD COLUMN gap_flag BOOLEAN""")
    con.execute("""UPDATE country_metrics SET gap_flag = abs(site_vs_pooled_gap_pts) > 5""")
    con.execute("ALTER TABLE site_metrics ADD COLUMN in_scope BOOLEAN")
    con.execute("UPDATE site_metrics SET in_scope = site_id NOT IN (%s)" % ",".join(f"'{x}'" for x in OUT_OF_SCOPE))
    con.execute("CREATE OR REPLACE TABLE analysis_meta AS SELECT ? AS anchor_promoted", [P])
    con.execute("""
    CREATE OR REPLACE TABLE country_vs_policy AS
    SELECT c.*, p.policy_level, p.policy_name, p.source_url policy_source, p.notes policy_notes
    FROM country_metrics c LEFT JOIN read_csv_auto(?, header=true, all_varchar=true) p USING(country_iso2)
    """, [str(ROOT / "data" / "policy.csv")])


def route_needs(con):
    """Sites whose plain (basic) request failed and that loaded only on the next route. LU starts on
    residential by design, so its residential cases are not counted as 'needed'."""
    df = con.execute("""
      SELECT country_iso2, count(*) sites,
        count(*) FILTER (needed_geo) needed_geo,
        count(*) FILTER (needed_residential AND country_iso2 <> 'LU') needed_residential_excl_lu_by_design,
        count(*) FILTER (needed_residential AND country_iso2 = 'LU') residential_by_design_lu
      FROM site_metrics GROUP BY 1 ORDER BY 1""").df()
    df.to_csv(OUT / "route_needs_by_country.csv", index=False)
    return df


def export(con):
    OUT.mkdir(exist_ok=True)
    sm = con.execute("SELECT * FROM site_metrics ORDER BY country_iso2, site_id").df()
    sm.to_csv(OUT / "site_metrics.csv", index=False)
    cm = con.execute("SELECT * FROM country_metrics ORDER BY A_odf_share DESC NULLS LAST").df()
    cm.insert(0, "rank", range(1, len(cm) + 1))
    cm.to_csv(OUT / "country_ranking.csv", index=False)
    cvp = con.execute("SELECT * FROM country_vs_policy ORDER BY A_odf_share DESC NULLS LAST").df()
    cvp.to_csv(OUT / "country_vs_policy.csv", index=False)
    route_needs(con)
    if con.execute("SELECT count(*) FROM homepage_hosts").fetchone()[0]:
        con.execute("SELECT * FROM homepage_hosts ORDER BY site_id, host").df().to_csv(OUT / "homepage_hosts.csv", index=False)
    return sm, cm, cvp


def summary(con):
    q = lambda s: con.execute(s).fetchall()
    print("site status:", q("SELECT status, count(*) FROM site_metrics GROUP BY 1 ORDER BY 2 DESC"))
    print("doc totals:", q("SELECT format_group, count(*) FROM doc_links GROUP BY 1 ORDER BY 2 DESC"))
    print("policy groups (country-level A, descriptive only):")
    for r in q("""SELECT policy_level, count(*), round(avg(A_odf_share),4), round(median(A_odf_share),4)
                  FROM country_vs_policy GROUP BY 1 ORDER BY 1"""):
        print("  ", r)


if __name__ == "__main__":
    con = connect()
    build(con)
    export(con)
    summary(con)
    from .charts import make_all
    make_all(con)
