"""Print the ten countries with the highest ODF share from outputs/country_ranking.csv.

Run from the project root: python scripts/show_results.py"""
import pandas as pd
cr = pd.read_csv("outputs/country_ranking.csv")
t = cr.sort_values("A_odf_share", ascending=False).head(10)
out = pd.DataFrame({"country": t.country_iso2, "ODF site-mean": (t.A_odf_share*100).round(1).astype(str)+"%",
   "ODF pooled": (t.doclevel_odf_share*100).round(1).astype(str)+"%",
   "sites linking ODF": t.odf_sites.astype(int).astype(str)+" of "+t.sites_with_docs.astype(int).astype(str),
   "usable sites": t.sites_with_editable.astype(int), "low conf.": t.low_confidence.map({True:"yes",False:""})})
print(out.to_string(index=False))
