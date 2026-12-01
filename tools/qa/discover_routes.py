#!/usr/bin/env python3
"""Route discovery for QA (no network): every HTML page in the site directory (as Netlify serves it
with Pretty URLs), every sitemap URL, and every historical route in the production reference.
New pages are therefore picked up automatically by the SEO, browser, responsive and accessibility
checks; historical routes are never dropped.

Usage: python3 -I tools/qa/discover_routes.py [site_dir] [--json]
"""
import json, re, sys
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
NON_PAGES = ('/robots.txt', '/sitemap.xml')


def lang_of(path):
    return 'en' if path.startswith('/en/') else 'ru' if path.startswith('/ru/') else 'es'


def file_route(rel):
    if rel == 'index.html':
        return '/'
    if rel.endswith('/index.html'):
        return '/' + rel[:-len('index.html')]
    return '/' + rel[:-len('.html')]


def discover(site=REPO / 'site', include_reference=True):
    site = Path(site)
    routes = {}
    for fp in sorted(site.rglob('*.html')):
        routes.setdefault(file_route(fp.relative_to(site).as_posix()), set()).add('file')
    sm = site / 'sitemap.xml'
    if sm.exists():
        for loc in re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', sm.read_text(encoding='utf-8', errors='replace')):
            u = urlsplit(loc)
            if u.netloc in ('akstudio.es', 'www.akstudio.es', ''):
                routes.setdefault(u.path or '/', set()).add('sitemap')
    if include_reference:
        for line in (REPO / 'tools/baseline/live_reference.tsv').read_text().splitlines():
            if line.startswith('P\t'):
                p = line.split('\t')[1]
                if p not in NON_PAGES:
                    routes.setdefault(p, set()).add('reference')
    return [{'path': p, 'lang': lang_of(p), 'sources': sorted(s)} for p, s in sorted(routes.items())]


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    r = discover(Path(args[0]) if args else REPO / 'site')
    if '--json' in sys.argv:
        print(json.dumps(r, indent=1))
    else:
        new = [x['path'] for x in r if 'reference' not in x['sources']]
        print(f'routes: {len(r)} ({sum("reference" in x["sources"] for x in r)} historical, {len(new)} new)')
        for p in new: print('  new', p)
