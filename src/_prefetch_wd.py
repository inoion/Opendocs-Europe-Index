"""Warm the Wikidata cache with 3 parallel workers (WDQS-friendly)."""
from concurrent.futures import ThreadPoolExecutor
from .build_sites import *
from .build_sites import _vals, _CITY_T
jobs=[]
for iso,q in EU.items():
    a={"q":q,"lang":LANG[iso]}
    jobs += [(f"{iso}_national", Q_NATIONAL % {**a,"types":_vals(NAT_T)}),
             (f"{iso}_city", Q_CITY % a),
             (f"{iso}_regional", Q_REGIONAL % a), (f"{iso}_regional2", Q_REGIONAL2 % a)]
def run(j):
    r=sparql(*j); print(j[0], len(r), flush=True)
with ThreadPoolExecutor(3) as ex: list(ex.map(run, jobs))
