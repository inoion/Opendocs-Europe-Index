"""Sensitivity views of the headline (no credits, reads DuckDB only).

dedup:    sites that share a host can reach the same page URL, and the same document link can be counted under
          two site_ids. Here each page URL is given to one site (the site whose homepage URL is the longest
          prefix of the page URL, else the lowest site_id), and each document link (link_norm) is counted
          once overall (the lowest site_id that still holds it).
in_scope: excludes 5 sites that are not national/regional/local government of an EU member state
          (SE0973 uu.se, NL0716 icj-cij.org, CY0175-CY0177 Northern Cyprus municipalities).
Writes outputs/sensitivity_headline.csv and outputs/dedup_sensitivity.csv.
"""
import re

import pandas as pd

from .analysis import OUT, OUT_OF_SCOPE
from .db import connect


def _norm(u):
    u = re.sub(r"^https?://(www\.)?", "", (u or "").lower())
    return u


def dedup_links(con):
    dl = con.execute("SELECT site_id, page_url, link_norm, format_group, source FROM doc_links").df()
    home = dict(con.execute("SELECT site_id, homepage_url FROM sites").fetchall())
    pages = dl[dl.source == "page"][["site_id", "page_url"]].drop_duplicates()
    shared = pages.groupby("page_url").site_id.nunique()
    shared = set(shared[shared > 1].index)

    def owner(g):
        p = _norm(g.name)
        cands = sorted(g.site_id)
        best = max(cands, key=lambda s: (p.startswith(_norm(home.get(s, "")).rstrip("/")) * len(_norm(home.get(s, ""))), -int(re.sub(r"\D", "", s) or 0)))
        return best

    own = pages[pages.page_url.isin(shared)].groupby("page_url").apply(owner).to_dict()
    keep = dl.apply(lambda r: r.source != "page" or r.page_url not in own or own[r.page_url] == r.site_id, axis=1)
    d = dl[keep].sort_values("site_id").drop_duplicates("link_norm", keep="first")
    return d, len(shared), len(dl) - len(d)


def site_table(con, dl):
    sm = con.execute("SELECT site_id, country_iso2, status FROM site_metrics").df()
    c = dl.pivot_table(index="site_id", columns="format_group", values="link_norm", aggfunc="count", fill_value=0)
    for k in ("ODF", "OOXML", "legacy", "PDF", "other"):
        if k not in c:
            c[k] = 0
    t = sm.merge(c.reset_index(), on="site_id", how="left").fillna(0)
    t = t[~t.status.str.startswith("zero_pages")]
    t["editable"] = t.ODF + t.OOXML + t.legacy
    t["known"] = t.editable + t.PDF + t.other
    return t


def headline(t, label):
    e = t[t.editable > 0]
    k = t[t.known > 0]
    return dict(view=label, sites_with_docs=len(k), sites_with_odf=int((k.ODF > 0).sum()),
                B_share_sites_with_odf=round((k.ODF > 0).mean(), 4), sites_with_editable=len(e),
                A_odf_site_mean=round((e.ODF / e.editable).mean(), 4),
                ooxml_site_mean=round((e.OOXML / e.editable).mean(), 4),
                legacy_site_mean=round((e.legacy / e.editable).mean(), 4),
                pdf_site_mean=round((k.PDF / k.known).mean(), 4),
                pooled_odf=round(e.ODF.sum() / e.editable.sum(), 4),
                pooled_ooxml=round(e.OOXML.sum() / e.editable.sum(), 4),
                pooled_legacy=round(e.legacy.sum() / e.editable.sum(), 4),
                editable_links=int(e.editable.sum()), odf_links=int(e.ODF.sum()))


def country(t):
    e = t[t.editable > 0].assign(s=lambda x: x.ODF / x.editable)
    k = t[t.known > 0]
    return pd.DataFrame(dict(
        A_odf_share_dedup=e.groupby("country_iso2").s.mean(),
        B_sites_with_odf_dedup=k.groupby("country_iso2").ODF.apply(lambda v: (v > 0).mean()),
        doclevel_odf_share_dedup=e.groupby("country_iso2").apply(lambda g: g.ODF.sum() / g.editable.sum()),
        sites_with_editable_dedup=e.groupby("country_iso2").size())).reset_index()


def main():
    con = connect(read_only=True)
    full = con.execute("SELECT site_id, page_url, link_norm, format_group, source FROM doc_links").df()
    dd, n_shared, n_dropped = dedup_links(con)
    t_all, t_dd = site_table(con, full), site_table(con, dd)
    ins = lambda t: t[~t.site_id.isin(OUT_OF_SCOPE)]
    h = pd.DataFrame([headline(t_all, "all 999 sites"), headline(ins(t_all), "994 in scope"),
                      headline(t_dd, "all, shared URLs counted once"),
                      headline(ins(t_dd), "994 in scope, shared URLs counted once")])
    h.to_csv(OUT / "sensitivity_headline.csv", index=False)
    base = con.execute("SELECT country_iso2, A_odf_share, B_sites_with_odf, doclevel_odf_share FROM country_metrics").df()
    cd = base.merge(country(t_dd), on="country_iso2", how="left")
    cd.to_csv(OUT / "dedup_sensitivity.csv", index=False)
    print(f"shared page URLs: {n_shared}; doc-link rows dropped by dedup: {n_dropped}")
    print(h.T.to_string())
    cd["dA"] = (cd.A_odf_share_dedup - cd.A_odf_share).abs()
    print(cd.sort_values("dA", ascending=False).head(6).round(4).to_string())


if __name__ == "__main__":
    main()
