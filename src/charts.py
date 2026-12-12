"""PNG charts (matplotlib). Palette: reference dataviz palette, slots 1-3 (validated adjacent order)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

from .db import ROOT

OUT = ROOT / "outputs"
ODF, OOXML, LEGACY = "#257de0", "#f47230", "#00b894"   # slots 1, 2, 3
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
plt.rcParams.update({"font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": TEXT2,
                     "xtick.color": TEXT2, "ytick.color": TEXT, "axes.titlesize": 11,
                     "axes.titleweight": "bold", "axes.titlelocation": "left", "figure.dpi": 150})


def _clean(ax):
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.tick_params(axis="y", length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.6)
    ax.set_axisbelow(True)


def _label(r):
    tag = []
    if r.gap_flag:
        tag.append("†")
    if r.one_site:
        tag.append("one site")
    t = f"{r.A_odf_share:.1%} site-mean · {r.doclevel_odf_share:.1%} pooled · {r.odf_sites} of {r.sites_with_docs} sites link ODF"
    return t + (f"  [{', '.join(tag)}]" if tag else "")


def _bars(ax, d, labels):
    """Bar = mean of per-site ODF shares; dark tick = pooled (document-level) share."""
    y = range(len(d))
    bars = ax.barh(list(y), d.A_odf_share * 100, color=ODF, height=0.68,
                   hatch=["////" if lc else "" for lc in d.low_confidence], edgecolor="white", linewidth=0,
                   label="Mean of per-site ODF shares")
    ax.scatter(d.doclevel_odf_share * 100, list(y), marker="|", s=90, linewidths=2, color=TEXT, zorder=3,
               label="Pooled share (all editable links)")
    ax.set_yticks(list(y), labels)
    xmax = max(5, d.A_odf_share.max() * 100)
    for b, r in zip(bars, d.itertuples()):
        x = max(b.get_width(), r.doclevel_odf_share * 100)
        ax.text(x + xmax * 0.02, b.get_y() + b.get_height() / 2, _label(r), va="center", fontsize=6.5, color=TEXT2)
    ax.set_xlim(0, xmax * 2.5)
    ax.set_xlabel("ODF share of editable document links (%)")
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch
    ax.legend([Patch(color=ODF), Line2D([], [], marker="|", ls="", ms=9, mew=2, color=TEXT)],
              ["Mean of per-site ODF shares", "Pooled share (all editable links)"],
              loc="lower right", frameon=False, fontsize=7)


def ranking(cm):
    d = cm.dropna(subset=["A_odf_share"]).sort_values("A_odf_share").reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8, 0.27 * len(d) + 1.9))
    _bars(ax, d, [f"{r.country_iso2}{' *' if r.low_confidence else ''}" for r in d.itertuples()])
    ax.set_title("ODF share of editable office-document links on EU government sites")
    _clean(ax)
    fig.text(0.01, 0.005, "Editable = ODF + OOXML + legacy MS; PDF excluded. Bar = mean of per-site shares (sites with editable links); "
             "tick = pooled share of all editable links.\n† site-mean and pooled differ by more than 5 points. 'one site' = ODF "
             "share comes from a single site. * hatched = fewer than 15 sites with editable links.\n"
             "Sites linking ODF counted among sites with any document link. Sample of up to 100 pages per site (200 for 30 pilot sites).",
             fontsize=6, color=TEXT2)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(OUT / "chart_country_ranking.png")
    plt.close(fig)


def stacked(cm):
    d = cm.dropna(subset=["A_odf_share"]).sort_values("A_odf_share")
    fig, ax = plt.subplots(figsize=(7, 0.26 * len(d) + 1.6))
    left = 0
    for col, color, name in [("A_odf_share", ODF, "ODF"), ("C_ooxml_share", OOXML, "OOXML (docx/xlsx/pptx)"),
                             ("C_legacy_share", LEGACY, "Legacy MS (doc/xls/ppt)")]:
        v = d[col].fillna(0) * 100
        ax.barh([f"{r.country_iso2} ({r.sites_with_editable})" for r in d.itertuples()], v, left=left, color=color, height=0.7, label=name, edgecolor="white", linewidth=1)
        left = left + v
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of editable document links, mean of sites (%)")
    ax.set_title("Editable document formats linked from EU government sites")
    _clean(ax)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    h, l = ax.get_legend_handles_labels()
    fig.legend(h, l, loc="lower center", bbox_to_anchor=(0.5, 0.025), ncol=3, frameon=False, fontsize=7.5)
    fig.text(0.01, 0.005, "(n) = sites with editable links. Mean of per-site shares. PDF reported separately "
             "(country_ranking.csv, C_pdf_share).", fontsize=6.5, color=TEXT2)
    fig.savefig(OUT / "chart_format_mix.png")
    plt.close(fig)


def policy(cvp):
    """Bars grouped by each country's stated policy level; n beside every bar."""
    order = ["mandate", "comply-or-explain", "target", "recommendation", "both allowed, neither required", "not checked"]
    d = cvp.dropna(subset=["A_odf_share"]).copy()
    d["g"] = d.policy_level.map({g: i for i, g in enumerate(order)}).fillna(len(order))
    d = d.sort_values(["g", "A_odf_share"], ascending=[False, True]).reset_index(drop=True)
    fig, ax = plt.subplots(figsize=(8, 0.27 * len(d) + 2.4))
    _bars(ax, d, [f"{r.country_iso2}{' *' if r.low_confidence else ''}  {r.policy_level}" for r in d.itertuples()])
    prev = None
    for i, r in enumerate(d.itertuples()):
        if prev is not None and r.policy_level != prev:
            ax.axhline(i - 0.5, color=TEXT2, linewidth=0.6)
        prev = r.policy_level
    ax.set_title("ODF share, grouped by each country's stated ODF policy")
    _clean(ax)
    fig.text(0.01, 0.005,
             "Policy level from each country's own source (policy.csv). 'both allowed' = ODF and OOXML both admitted, neither required "
             "(SK, PL, IT, DK). 'not checked' = policy not established\nin this review. NL is comply-or-explain (2009 list). "
             "BE: the 2006 rule covers federal departments only; the only Belgian site with an ODF link is a commune (Anderlecht). "
             "\nOne site each: PT (National Library of Portugal, 3 ODF of 5 editable links), FR (Ministry of Justice), "
             "DE (Schleswig-Holstein, 1 ODF of 3).\nDescriptive only; no causal claim. Bar = site-mean, tick = pooled; "
             "† gap > 5 points; * hatched = fewer than 15 sites with editable links.",
             fontsize=6, color=TEXT2)
    fig.tight_layout(rect=(0, 0.095, 1, 1))
    fig.savefig(OUT / "chart_policy.png")
    plt.close(fig)


def hosts(con):
    df = con.execute("""SELECT coalesce(provider, registrable) p, count(DISTINCT site_id) n
                        FROM homepage_hosts WHERE third_party AND method='static' GROUP BY 1 ORDER BY 2 DESC LIMIT 15""").df()
    if df.empty:
        return
    total = con.execute("SELECT count(DISTINCT site_id) FROM homepage_hosts WHERE method='static'").fetchone()[0]
    df = df.iloc[::-1]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    b = ax.barh(df.p, df.n / total * 100, color=ODF, height=0.7)
    for bar, n in zip(b, df.n):
        ax.text(bar.get_width() + 0.5, bar.get_y() + bar.get_height() / 2, f"{n / total:.0%}", va="center",
                fontsize=7, color=TEXT2)
    ax.set_xlabel(f"Share of homepages loading from provider (n={total})")
    ax.set_title("Third-party hosts in government homepage HTML")
    _clean(ax)
    fig.text(0.01, 0.005, "Static (non-rendered) HTML; undercounts JS-loaded hosts. In a rendered sample of 97 sites, 48% showed more\n"
             "third-party domains (mean 2.3 static vs 2.9 rendered).",
             fontsize=6.5, color=TEXT2)
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(OUT / "chart_homepage_hosts.png")
    plt.close(fig)


def make_all(con):
    OUT.mkdir(exist_ok=True)
    cm = con.execute("SELECT * FROM country_metrics").df()
    cvp = con.execute("SELECT * FROM country_vs_policy").df()
    ranking(cm)
    stacked(cm)
    policy(cvp)
    hosts(con)
