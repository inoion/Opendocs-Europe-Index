"""Compare Python's robots.txt parser with the RFC 9309 matcher used by the crawler.

Run from the project root: python scripts/robots_compare.py"""
import sys; sys.path.insert(0, ".")
from urllib.robotparser import RobotFileParser
from src.robots import Robots
txt = """User-agent: *
Disallow: /
Allow: /Redaktion/
Allow: /$"""
print(txt, "\n")
std = RobotFileParser(); std.parse(txt.splitlines())
rfc = Robots(txt)
print(f"{'URL':42} {'urllib (first match)':>22} {'RFC 9309 (longest)':>20}")
for u in ["https://example.de/", "https://example.de/Redaktion/press.html", "https://example.de/intern/"]:
    a = "allowed" if std.can_fetch("OpenDocsEuropeIndex", u) else "BLOCKED"
    b = "allowed" if rfc.can_fetch(u) else "BLOCKED"
    print(f"{u:42} {a:>22} {b:>20}")
