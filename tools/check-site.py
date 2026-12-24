#!/usr/bin/env python3
"""Static site checker (standard library only).

Usage, from the repository root:   python3 tools/check-site.py

Checks every HTML page for: broken internal links/assets/anchors, title and
description presence and length, canonical URL, one <h1>, image alt/width/height,
valid JSON-LD, Open Graph image existence, and sitemap coverage.
Exit status is 1 if anything fails, so it can run in CI.
"""
import json
import os
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://www.island-integration.com"


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.refs, self.ids, self.imgs, self.h1, self.meta, self.ld = [], set(), [], 0, {}, []
        self.title, self._in_title, self._in_ld, self.canonical = "", False, False, None
        self.duplicates, self.idrefs, self.service_slugs = set(), set(), []

    def handle_starttag(self, tag, a):
        a = dict(a)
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
            if k:
                self.meta[k] = a.get("content", "")
        elif tag == "link":
            if a.get("rel") == "canonical":
                self.canonical = a.get("href")
            if a.get("href"):
                self.refs.append(a["href"])
        elif tag == "script":
            if a.get("type") == "application/ld+json":
                self._in_ld = True
            if a.get("src"):
                self.refs.append(a["src"])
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
        noindex = "noindex" in p.meta.get("robots", "")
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
        for blob in p.ld:
            try:
                doc = json.loads(blob)
                for node in doc.get("@graph", []):
                    if node.get("@type") == "Blog":
                        urls = [post.get("url") for post in node.get("blogPost", [])]
                        if Counter(urls) != Counter(posts):
                            fail(f, "blog metadata must list each article once")
                if rel == "index.html":
                    urls = [node.get("url") for node in doc.get("@graph", []) if node.get("@type") == "Service"]
                    if Counter(urls) != Counter(SITE + "/" + s for s in services):
                        fail(f, "homepage metadata must list each service once")
            except ValueError as e:
                fail(f, f"invalid JSON-LD: {e}")
        for ref in p.refs:
            url = urlparse(urljoin(expected, ref))
            if url.scheme not in ("https", "http") or url.netloc != urlparse(SITE).netloc:
                continue
            path = unquote(url.path).lstrip("/") or "index.html"
            if path.endswith("/"):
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
    if Path(ROOT, "CNAME").read_text().strip() != urlparse(SITE).hostname:
        fail(Path(ROOT, "CNAME"), "custom domain differs from canonical host")
    if "Sitemap: " + SITE + "/sitemap.xml" not in Path(ROOT, "robots.txt").read_text().splitlines():
        fail(Path(ROOT, "robots.txt"), "missing sitemap address")

    print(f"Checked {len(parsed)} pages")
    for w in warns: print("WARN ", w)
    for x in fails: print("FAIL ", x)
    print(f"{len(fails)} failure(s), {len(warns)} warning(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
