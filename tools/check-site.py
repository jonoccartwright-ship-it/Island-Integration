#!/usr/bin/env python3
"""Static site checker (standard library only).

Usage, from the repository root:   python3 tools/check-site.py

Checks every HTML page for: broken internal links/assets/anchors, title and
description presence and length, canonical URL, one <h1>, image alt/width/height,
structured data, social images, indexability, asset versions and script policy.
Exit status is 1 if anything fails, so it can run in CI.
"""
import hashlib
import json
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://www.island-integration.com"
HOST = urlparse(SITE).hostname
ASSETS = ("assets/js/site.js", "assets/css/site.css")
AREA_NAMES = {
    "albany": {"Albany"},
    "family-islands": {"Family Islands", "Exuma", "Eleuthera", "Harbour Island", "Abaco"},
    "lyford-cay": {"Lyford Cay"},
    "ocean-club-paradise-island": {"Ocean Club", "Paradise Island"},
    "old-fort-bay": {"Old Fort Bay"},
}
LOCAL_AREAS = set().union(*AREA_NAMES.values())
CSP_RULES = {
    "base-uri": "'none'", "frame-src": "'none'", "worker-src": "'none'",
    "object-src": "'none'", "form-action": "'self'",
}


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.imgs, self.h1, self.meta, self.ld = [], set(), [], 0, {}, []
        self.title, self._in_title, self._in_ld, self.canonical = "", False, False, None
        self.duplicates, self.idrefs, self.service_slugs = set(), set(), []
        self.directives, self.robots, self.inline_js = {}, set(), False
        self.assets = []

    def handle_starttag(self, tag, a):
        a = dict(a)
        if any(key.startswith("on") for key in a):
            self.inline_js = True
        for attr in ("href", "src", "action", "formaction"):
            if attr in a and urlparse(a[attr] or "").scheme == "javascript":
                self.inline_js = True
        if "id" in a:
            if a["id"] in self.ids:
                self.duplicates.add(a["id"])
            self.ids.add(a["id"])
        for attr in ("aria-controls", "aria-labelledby", "aria-describedby", "for"):
            self.idrefs.update((a.get(attr) or "").split())
        if tag == "option" and a.get("data-service"):
            self.service_slugs.append(a["data-service"])
        if tag == "title":
            self._in_title = True
        elif tag == "h1":
            self.h1 += 1
        elif tag == "meta":
            k = a.get("name") or a.get("property")
            content = a.get("content") or ""
            if k:
                self.meta[k] = content
                if k.lower() in ("robots", "googlebot", "bingbot"):
                    self.robots.update(content.lower().replace(",", " ").split())
            if (a.get("http-equiv") or "").lower() == "content-security-policy":
                for part in content.split(";"):
                    tokens = part.split()
                    if tokens:
                        self.directives.setdefault(tokens[0].lower(), tokens[1:])
        elif tag == "link":
            if a.get("rel") == "canonical":
                self.canonical = a.get("href")
            if a.get("href"):
                self.refs.append(a["href"])
                if "stylesheet" in (a.get("rel") or "").split():
                    self.assets.append(a["href"])
        elif tag == "script":
            if (a.get("type") or "").strip().lower() == "application/ld+json":
                self._in_ld = True
            elif a.get("src"):
                self.refs.append(a["src"])
                self.assets.append(a["src"])
            else:
                self.inline_js = True
        elif tag == "a" and a.get("href"):
            self.refs.append(a["href"])
        elif tag in ("img", "source", "video"):
            for k in ("src", "poster", "data-webm", "data-mp4"):
                if a.get(k):
                    self.refs.append(a[k])
            for s in (a.get("srcset") or "").split(","):
                if s.strip():
                    self.refs.append(s.strip().split()[0])
            if tag == "img":
                self.imgs.append(a)

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "script":
            self._in_ld = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self.ld.append(data)


def main():
    # Keep URL paths POSIX and case-sensitive, even on a Windows filesystem.
    paths = set()
    for base, directories, files in os.walk(ROOT):
        directories[:] = [d for d in directories if d not in (".git", "node_modules", "tools", "__pycache__")]
        paths.update(Path(base, f).relative_to(ROOT).as_posix() for f in files)
    pages = [os.path.join(ROOT, rel) for rel in sorted(paths) if rel.endswith(".html")]
    if not pages or "index.html" not in paths:
        sys.exit("Missing homepage or no HTML pages found")
    if "404.html" not in paths:
        sys.exit("Missing custom 404 page")
    versions = {}
    for asset in ASSETS:
        if asset not in paths:
            sys.exit(f"Missing shared asset {asset}")
        # A Windows checkout may use CRLF instead of the LF bytes on Pages.
        content = Path(ROOT, asset).read_bytes().replace(b"\r\n", b"\n")
        versions[asset] = hashlib.sha256(content).hexdigest()[:10]
    parsed = {}
    for f in pages:
        p = Page()
        p.feed(Path(f).read_text(encoding="utf-8"))
        p.close()
        parsed[f] = p

    fails, warns = [], []

    def fail(f, msg):
        fails.append(f"{os.path.relpath(f, ROOT)}: {msg}")

    def warn(f, msg):
        warns.append(f"{os.path.relpath(f, ROOT)}: {msg}")

    titles, descs, indexed = {}, {}, set()
    services = {p for p in paths if p.startswith("services/") and p.endswith(".html")}
    posts = {SITE + "/" + p for p in paths if p.startswith("posts/") and p.endswith(".html")}
    for f, p in parsed.items():
        rel = Path(f).relative_to(ROOT).as_posix()
        expected = SITE + "/" + ("" if rel == "index.html" else rel)
        for duplicate in sorted(p.duplicates):
            fail(f, f"duplicate id {duplicate}")
        for missing in sorted(p.idrefs - p.ids):
            fail(f, f"missing label or ARIA target {missing}")
        if rel == "index.html" and Counter(p.service_slugs) != Counter(Path(s).stem for s in services):
            fail(f, "consultation choices must match the service pages")
        noindex = bool(p.robots & {"noindex", "none"})
        if noindex != (rel == "404.html"):
            fail(f, "only the custom 404 page should be noindex")
        for directive, value in CSP_RULES.items():
            if p.directives.get(directive) != [value]:
                fail(f, f"expected CSP {directive} {value}")
        script_rules = ("default-src", "script-src", "script-src-elem", "script-src-attr")
        if p.inline_js or any("'unsafe-inline'" in p.directives.get(rule, []) for rule in script_rules):
            fail(f, "inline JavaScript must remain disabled")
        linked = [urlparse(urljoin(expected, ref)) for ref in p.assets]
        for asset, version in versions.items():
            urls = [url for url in linked if url.netloc == HOST and url.path == "/" + asset]
            if len(urls) != 1 or parse_qs(urls[0].query).get("v") != [version]:
                fail(f, f"expected one local reference to {asset}?v={version}")
        t, d = p.title.strip(), p.meta.get("description", "")
        if not t: fail(f, "missing <title>")
        elif len(t) > 65: warn(f, f"title is {len(t)} chars (aim for <= 60-65)")
        if not d: fail(f, "missing meta description")
        elif not 70 <= len(d) <= 165: warn(f, f"description is {len(d)} chars (aim for 70-160)")
        if t in titles: fail(f, f"duplicate title with {titles[t]}")
        if d in descs: fail(f, f"duplicate description with {descs[d]}")
        titles[t], descs[d] = rel, rel
        if p.h1 != 1: fail(f, f"{p.h1} <h1> elements (expected 1)")
        if not noindex:
            indexed.add(expected)
            if p.canonical != expected or p.meta.get("og:url") != expected:
                fail(f, f"canonical and og:url must match {expected}")
            for k in ("og:title", "og:description", "og:image", "og:image:alt", "twitter:card", "twitter:image", "twitter:image:alt"):
                if not p.meta.get(k): fail(f, f"missing {k}")
            img = p.meta.get("og:image", "")
            if not img.startswith(SITE + "/public/og/") or img != p.meta.get("twitter:image"):
                fail(f, "sharing images must use the same local URL")
            p.refs.append(img)
            if not p.ld:
                fail(f, "missing JSON-LD")
        for i in p.imgs:
            src = i.get("src", "?")
            if "alt" not in i: fail(f, f"<img {src}> missing alt")
            if not (i.get("width") and i.get("height")): warn(f, f"<img {src}> missing width/height (layout shift)")
        nodes = []
        for blob in p.ld:
            try:
                doc = json.loads(blob)
                graph = doc.get("@graph", [doc]) if isinstance(doc, dict) else doc
                if not isinstance(graph, list) or not all(isinstance(node, dict) for node in graph):
                    raise ValueError("expected a node or a list of nodes")
                nodes.extend(graph)
            except ValueError as e:
                fail(f, f"invalid JSON-LD: {e}")
        for node in nodes:
            if node.get("@type") == "Blog":
                urls = [post.get("url") for post in node.get("blogPost", [])]
                if Counter(urls) != Counter(posts):
                    fail(f, "blog metadata must list each article once")
            if node.get("@type") == "LocalBusiness":
                profiles = node.get("sameAs", [])
                if not isinstance(profiles, list):
                    profiles = [profiles]
                for profile in profiles:
                    link = urlparse(str(profile))
                    if ("." + (link.hostname or "")).endswith(".linkedin.com") and link.path.startswith("/in/"):
                        fail(f, "personal LinkedIn profile in LocalBusiness.sameAs")
        if rel == "about.html" and not any(node.get("@type") == "AboutPage" for node in nodes):
            fail(f, "missing AboutPage metadata")
        service_nodes = [node for node in nodes if node.get("@type") == "Service"]
        if rel == "index.html":
            urls = [node.get("url") for node in service_nodes]
            if Counter(urls) != Counter(SITE + "/" + s for s in services):
                fail(f, "homepage metadata must list each service once")
        if rel.startswith("areas/"):
            places = [node.get("areaServed") for node in service_nodes if node.get("url") == expected]
            covered = places[0] if len(places) == 1 else []
            if not isinstance(covered, list):
                covered = [covered]
            names = {place.get("name") if isinstance(place, dict) else place for place in covered}
            required = AREA_NAMES.get(Path(rel).stem, set())
            if not names or None in names or names & LOCAL_AREAS != required:
                fail(f, "Service.areaServed must match the local coverage of this area page")
        for ref in p.refs:
            url = urlparse(urljoin(expected, ref))
            if url.scheme not in ("https", "http") or url.netloc != HOST:
                continue
            path = unquote(url.path).lstrip("/")
            if path == "index.html":
                fail(f, f"use the canonical homepage path / in {ref}")
            slugs = parse_qs(url.query, keep_blank_values=True).get("service")
            if slugs:
                if path or len(slugs) != 1 or f"services/{slugs[0]}.html" not in services or url.fragment != "contact":
                    fail(f, f"invalid service consultation link: {ref}")
            if not path or path.endswith("/"):
                path += "index.html"
            target = os.path.join(ROOT, path)
            frag = unquote(url.fragment)
            if path not in paths:
                fail(f, f"broken reference: {ref}")
            elif frag and target.endswith(".html") and target in parsed and frag not in parsed[target].ids:
                fail(f, f"anchor #{frag} not found in {os.path.relpath(target, ROOT)}")

    sitemap = Path(ROOT, "sitemap.xml")
    tree = ET.parse(sitemap)
    locs = Counter((n.text or "").strip() for n in tree.findall("{*}url/{*}loc"))
    for url in sorted(indexed | locs.keys()):
        if url not in indexed or locs[url] != 1:
            fail(sitemap, f"expected {int(url in indexed)} entry for {url}, found {locs[url]}")
    if Path(ROOT, "CNAME").read_text().strip() != HOST:
        fail(Path(ROOT, "CNAME"), "custom domain differs from canonical host")
    robots = Path(ROOT, "robots.txt")
    crawler = RobotFileParser()
    crawler.parse(robots.read_text(encoding="utf-8").splitlines())
    if SITE + "/sitemap.xml" not in (crawler.site_maps() or []):
        fail(robots, "missing sitemap address")
    for url in sorted(indexed | {SITE + "/" + path for path in ASSETS}):
        if not all(crawler.can_fetch(bot, url) for bot in ("Googlebot", "Bingbot")):
            fail(robots, f"public page or asset blocked: {url}")

    print(f"Checked {len(parsed)} pages")
    for w in warns: print("WARN ", w)
    for x in fails: print("FAIL ", x)
    print(f"{len(fails)} failure(s), {len(warns)} warning(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
