"""Classify a few example links. The gov.pl link is real; the others are made up.

Run from the project root: python scripts/classify_links.py"""
import sys; sys.path.insert(0, ".")
from src.classify import classify
urls = [
 "https://ministry.example/uploads/budget.ods",
 "https://city.example/download.php?file=form.odt",
 "https://city.example/minutes/council-2025.DOC",
 "https://ministry.example/files/form.xlsx?v=3",
 "https://www.gov.pl/attachment/7710a550-92f6-42cc-b270-e11b93402820",
 "https://ministry.example/news/press-release",
]
for u in urls:
    r = classify(u)
    print(f"{(r[1] if r else 'not a document'):15} {(r[0] if r else ''):5} {u}")
