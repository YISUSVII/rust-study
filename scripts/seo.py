#!/usr/bin/env python3
"""Add SEO and AI-discovery metadata to a generated static site (docs/).

Idempotent and dependency-free. For every HTML page it injects a marked block
(canonical URL, robots, Open Graph, Twitter card, JSON-LD and Google Analytics 4)
into <head>, then writes sitemap.xml, robots.txt and llms.txt.

Example:
    python scripts/seo.py --docs docs --base /rust-study/ --name "Rust Study" \
        --description "Learn Rust from zero to ninja." --repo-url https://github.com/YISUSVII/rust-study
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
from pathlib import Path

ORIGIN = "https://yisusvii.github.io"
GA_ID = "G-TZCDP7ESTX"
AUTHOR = "yisusvii"
START, END = "<!-- seo:start -->", "<!-- seo:end -->"
BLOCK_RE = re.compile(rf"\s*{re.escape(START)}.*?{re.escape(END)}", re.S)
STRIP_RE = [
    re.compile(r'\s*<meta\s+(?:property|name)="(?:og|twitter):[^"]*"[^>]*>', re.I),
    re.compile(r'\s*<link\s+rel="canonical"[^>]*>', re.I),
    re.compile(r'\s*<meta\s+name="robots"[^>]*>', re.I),
]


def trim(text: str, limit: int = 158) -> str:
    text = " ".join(html.unescape(text).split())
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def strip_tags(fragment: str) -> str:
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment)).split())


def page_info(text: str, fallback_desc: str) -> tuple[str, str]:
    title = re.search(r"<title>(.*?)</title>", text, re.S)
    desc = re.search(r'<meta\s+name="description"\s+content="([^"]*)"', text)
    if desc:
        description = trim(desc.group(1))
    else:
        main = re.search(r"<main.*?</main>", text, re.S)
        body = main.group(0) if main else text
        paragraph = next((strip_tags(p) for p in re.findall(r"<p[^>]*>(.*?)</p>", body, re.S) if len(strip_tags(p)) > 40), "")
        description = trim(paragraph) if paragraph else fallback_desc
    return (strip_tags(title.group(1)) if title else "Untitled"), description


def canonical_for(base: str, rel: str) -> str:
    if rel == "index.html":
        return f"{ORIGIN}{base}"
    if rel.endswith("/index.html"):
        return f"{ORIGIN}{base}{rel[:-len('index.html')]}"
    return f"{ORIGIN}{base}{rel}"


def head_block(args, title: str, description: str, canonical: str, is_home: bool, noindex: bool) -> str:
    e = lambda s: html.escape(s, quote=True)  # noqa: E731
    image = f"{ORIGIN}{args.base}{args.og_image}"
    author = {"@type": "Person", "name": AUTHOR, "url": ORIGIN + "/"}
    site = {"@type": "WebSite", "@id": f"{ORIGIN}{args.base}#website", "url": f"{ORIGIN}{args.base}",
            "name": args.name, "description": args.description, "inLanguage": "en", "publisher": author}
    if is_home:
        graph = [site, {"@type": "Course", "name": args.name, "description": args.description,
                        "url": f"{ORIGIN}{args.base}", "inLanguage": "en", "isAccessibleForFree": True,
                        "provider": author}]
    else:
        graph = [{"@type": "TechArticle", "headline": title, "description": description, "url": canonical,
                  "inLanguage": "en", "author": author, "image": image,
                  "isPartOf": {"@type": "WebSite", "@id": site["@id"], "name": args.name, "url": site["url"]}}]
    ld = json.dumps({"@context": "https://schema.org", "@graph": graph}, ensure_ascii=False).replace("<", "\\u003c")
    robots = "noindex, follow" if noindex else "index, follow, max-image-preview:large, max-snippet:-1"
    lines = [START, f'<meta name="robots" content="{robots}">']
    if not noindex:
        lines.append(f'<link rel="canonical" href="{e(canonical)}">')
    lines += [
        f'<meta property="og:site_name" content="{e(args.name)}">',
        f'<meta property="og:title" content="{e(title)}">',
        f'<meta property="og:description" content="{e(description)}">',
        f'<meta property="og:type" content="{"website" if is_home else "article"}">',
        f'<meta property="og:url" content="{e(canonical)}">',
        f'<meta property="og:image" content="{e(image)}">',
        f'<meta property="og:image:alt" content="{e(args.name)}">',
        '<meta name="twitter:card" content="summary_large_image">',
        f'<meta name="twitter:title" content="{e(title)}">',
        f'<meta name="twitter:description" content="{e(description)}">',
        f'<meta name="twitter:image" content="{e(image)}">',
        f'<link rel="alternate" type="text/plain" href="{ORIGIN}{args.base}llms.txt" title="llms.txt">',
    ]
    if not noindex:
        lines.append(f'<script type="application/ld+json">{ld}</script>')
    lines += [
        f'<script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>',
        "<script>window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments);}"
        f"gtag('js',new Date());gtag('config','{GA_ID}',{{content_group:'{args.slug}'}});</script>",
        END,
    ]
    return "\n".join(lines)


def process(args) -> int:
    docs = Path(args.docs)
    if not (docs / args.og_image).exists():
        print(f"warning: {docs / args.og_image} is missing; og:image will 404", file=sys.stderr)
    entries = []
    for path in sorted(docs.rglob("*.html")):
        rel = path.relative_to(docs).as_posix()
        text = path.read_text()
        noindex = path.name == "404.html" or rel in getattr(args, "noindex", [])
        title, description = page_info(text, args.description)
        canonical = canonical_for(args.base, rel)
        text = BLOCK_RE.sub("", text)
        for pattern in STRIP_RE:
            text = pattern.sub("", text)
        if not re.search(r'<meta\s+name="description"', text):
            text = text.replace("</title>", f'</title>\n<meta name="description" content="{html.escape(description, quote=True)}">', 1)
        block = head_block(args, title, description, canonical, rel == "index.html", noindex)
        text = text.replace("</head>", block + "\n</head>", 1)
        path.write_text(text)
        if not noindex:
            entries.append((rel, title, description, canonical))

    urls = "".join(f"  <url><loc>{html.escape(c)}</loc></url>\n" for _, _, _, c in entries)
    (docs / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                      f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n')
    (docs / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\nSitemap: {ORIGIN}{args.base}sitemap.xml\n")

    groups: dict[str, list] = {}
    for rel, title, description, canonical in entries:
        top = rel.split("/")[0] if "/" in rel else ""
        groups.setdefault(top, []).append((title, description, canonical))
    out = [f"# {args.name}", "", f"> {args.description}", "",
           f"Written in English by {AUTHOR}. Source: {args.repo_url}. "
           f"Part of the study sites published at {ORIGIN}/ (blog index: {ORIGIN}/llms.txt).", ""]
    for top in sorted(groups, key=lambda t: (t != "", t)):
        heading = "Pages" if top == "" else top.replace("-", " ").replace("_", " ").title()
        out.append(f"## {heading}")
        out += [f"- [{t}]({c}): {trim(d, 140)}" for t, d, c in groups[top]]
        out.append("")
    (docs / "llms.txt").write_text("\n".join(out))
    print(f"SEO: processed {len(entries) + (1 if (docs / '404.html').exists() else 0)} pages in {docs}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--docs", default="docs")
    parser.add_argument("--base", required=True, help="URL path prefix, e.g. /rust-study/")
    parser.add_argument("--name", required=True)
    parser.add_argument("--description", required=True)
    parser.add_argument("--repo-url", required=True)
    parser.add_argument("--og-image", default="assets/og.png", help="path relative to docs/")
    parser.add_argument("--noindex", nargs="*", default=[], help="pages (relative to docs/) to keep out of search, e.g. placeholders")
    args = parser.parse_args()
    args.slug = args.base.strip("/")
    return process(args)


if __name__ == "__main__":
    sys.exit(main())
