"""robots.txt matcher following RFC 9309 (longest match wins, Allow wins ties, * and $ wildcards).

Python's urllib.robotparser applies the first matching rule in file order, so
"Disallow: /" followed by "Allow: /Redaktion/" blocks everything there; RFC 9309 allows /Redaktion/.
"""
import re
from urllib.parse import unquote, urlsplit


class Robots:
    def __init__(self, text: str = "", agent: str = "OpenDocsEuropeIndex"):
        self.agent = agent.lower()
        self.rules = []       # (allow: bool, pattern str, compiled)
        self.sitemaps = []
        groups, cur_agents, in_rules = [], [], False
        for raw in text.splitlines():
            line = raw.split("#", 1)[0].strip()
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            k, v = k.strip().lower(), v.strip()
            if k == "sitemap":
                if v:
                    self.sitemaps.append(v)
            elif k == "user-agent":
                if in_rules:
                    cur_agents, in_rules = [], False
                cur_agents.append(v.lower())
                if len(cur_agents) == 1:
                    groups.append((cur_agents, []))
            elif k in ("allow", "disallow"):
                in_rules = True
                if groups:
                    groups[-1][1].append((k == "allow", v))
        mine = [r for ags, rs in groups if any(a != "*" and a in self.agent for a in ags) for r in rs]
        if not any(any(a != "*" and a in self.agent for a in ags) for ags, _ in groups):
            mine = [r for ags, rs in groups if "*" in ags for r in rs]
        for allow, pat in mine:
            if pat == "" and not allow:
                continue  # "Disallow:" (empty) allows everything
            self.rules.append((allow, pat, self._compile(pat)))

    @staticmethod
    def _compile(pat):
        end = pat.endswith("$")
        body = pat[:-1] if end else pat
        rx = ".*".join(re.escape(unquote(p)) for p in body.split("*"))
        return re.compile(rx + ("$" if end else ""))

    def can_fetch(self, url: str) -> bool:
        p = urlsplit(url)
        path = unquote(p.path or "/") + (("?" + unquote(p.query)) if p.query else "")
        best, allow = -1, True
        for a, pat, rx in self.rules:
            if rx.match(path):
                n = len(pat)
                if n > best or (n == best and a):
                    best, allow = n, a
        return allow

    @classmethod
    def allow_all(cls):
        return cls("")

    @classmethod
    def disallow_all(cls):
        return cls("User-agent: *\nDisallow: /")


if __name__ == "__main__":
    t = "User-agent: *\nDisallow: /\nAllow: /Redaktion/\nAllow: /$\n\nUser-agent: MJ12bot\nDisallow: /\nSitemap: https://x/s.xml"
    r = Robots(t)
    assert r.can_fetch("https://x/Redaktion/a.html") and r.can_fetch("https://x/") and not r.can_fetch("https://x/b")
    assert Robots("User-agent: *\nDisallow:").can_fetch("https://x/a")
    assert not Robots("User-agent: *\nDisallow: /*.pdf$").can_fetch("https://x/a/b.pdf")
    assert Robots("User-agent: Googlebot\nDisallow: /\n\nUser-agent: *\nDisallow: /private").can_fetch("https://x/a")
    assert not Robots("User-agent: OpenDocsEuropeIndex\nDisallow: /\nUser-agent: *\nAllow: /").can_fetch("https://x/a")
    assert r.sitemaps == ["https://x/s.xml"]
    print("robots ok")
