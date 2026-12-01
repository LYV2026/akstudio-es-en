#!/usr/bin/env python3
"""Redirect destinations, internal link targets and anchor links (read-only HTTP GETs, local server).

  redirects : every rule in site/_redirects is requested; 301/302 rules must answer with that status
              and a Location equal to the declared destination, and the destination must end in 200
              (max 3 hops); 200 rewrites must answer 200.
  links     : every internal <a href> on every discovered page must resolve to 200 (redirects followed).
  anchors   : every internal link with a #fragment must point to an element with that id (or
              <a name>) on the target page (empty '#' and '#top' are exempt).

Pre-existing problems are recorded in tools/qa/baselines/links_known_issues.json; the check FAILS
on NEW issues only. Usage: python3 -I tools/qa/links_check.py http://127.0.0.1:8899 [--site site] [--update]
"""
import json, re, sys, urllib.request, urllib.error
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

sys.path.insert(0, __import__('os').path.dirname(__file__))
from discover_routes import discover  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
KNOWN = REPO / 'tools/qa/baselines/links_known_issues.json'
HOSTS = ('akstudio.es', 'www.akstudio.es')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))
_cache = {}


def get(base, path):
    if path not in _cache:
        try:
            r = OPENER.open(base + path, timeout=20)
            _cache[path] = (r.status, r.headers.get('Location'), r.read())
        except urllib.error.HTTPError as e:
            _cache[path] = (e.code, e.headers.get('Location'), e.read())
    return _cache[path]


def resolve(base, path, hops=3):
    """Follow redirects (same site only); return (final_status, final_path, body)."""
    for _ in range(hops + 1):
        st, loc, body = get(base, path)
        if st in (301, 302, 307, 308) and loc:
            u = urlsplit(urljoin(base + path, loc))
            if u.netloc and u.netloc not in (urlsplit(base).netloc,) + HOSTS:
                return st, path, b''
            path = u.path + (('?' + u.query) if u.query else '')
            continue
        return st, path, body
    return 'loop', path, b''


class Links(HTMLParser):
    def __init__(self):
        super().__init__(); self.hrefs = []; self.ids = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if a.get('id'): self.ids.add(a['id'])
        if tag == 'a' and a.get('name'): self.ids.add(a['name'])
        if tag == 'a' and a.get('href'): self.hrefs.append(a['href'].strip())


def main():
    base = sys.argv[1].rstrip('/'); update = '--update' in sys.argv
    site = Path(sys.argv[sys.argv.index('--site') + 1]) if '--site' in sys.argv else REPO / 'site'
    issues = set(); n_rules = n_links = n_anchors = 0

    for line in (site / '_redirects').read_text().splitlines():
        parts = line.split()
        if len(parts) < 3 or line.lstrip().startswith('#'):
            continue
        src, dst, code = parts[0], parts[1], parts[2].rstrip('!')
        n_rules += 1
        st, loc, _ = get(base, src)
        if code in ('301', '302'):
            lp = urlsplit(urljoin(base + src, loc or '')).path if loc else None
            if str(st) != code or lp != dst:
                issues.add(f'redirect:{src}:expected {code}->{dst} got {st}->{lp}')
            fst, fpath, _ = resolve(base, dst)
            if fst != 200:
                issues.add(f'redirect-destination:{src}->{dst}:{fst}')
        elif code == '200' and st != 200:
            issues.add(f'rewrite:{src}:{st}')

    pages = {}
    for r in discover(site):
        st, fpath, body = resolve(base, r['path'])
        if st == 200 and r['path'] not in ('/robots.txt', '/sitemap.xml'):
            p = Links(); p.feed(body.decode('utf-8', 'replace')); pages[r['path']] = p
    for src, p in pages.items():
        for href in p.hrefs:
            if href.startswith(('mailto:', 'tel:', 'javascript:', 'data:')):
                continue
            u = urlsplit(urljoin(base + src, href))
            if u.scheme not in ('http', 'https') or (u.netloc and u.netloc not in (urlsplit(base).netloc,) + HOSTS):
                continue
            target = u.path or '/'
            n_links += 1
            st, fpath, body = resolve(base, target + (('?' + u.query) if u.query else ''))
            if st != 200:
                issues.add(f'link:{src}->{target}:{st}'); continue
            frag = unquote(u.fragment)
            if frag and frag != 'top':
                n_anchors += 1
                tp = pages.get(fpath.split('?')[0])
                if tp is None:
                    tp = Links(); tp.feed(body.decode('utf-8', 'replace'))
                if frag not in tp.ids:
                    issues.add(f'anchor:{src}->{target}#{frag}')

    if update:
        KNOWN.write_text(json.dumps(sorted(issues), indent=1, ensure_ascii=False) + '\n')
        print(f'links baseline written: {len(issues)} known issues'); return 0
    known = set(json.loads(KNOWN.read_text())) if KNOWN.exists() else set()
    new = sorted(issues - known); resolved = sorted(known - issues)
    print(f'links: {n_rules} redirect rules, {len(pages)} pages, {n_links} internal links, {n_anchors} anchor links; '
          f'{len(issues)} issues ({len(issues & known)} known, {len(new)} NEW, {len(resolved)} resolved)')
    for i in new: print('  NEW ISSUE', i)
    for i in resolved: print('  resolved (update baseline)', i)
    return 1 if new else 0


if __name__ == '__main__':
    sys.exit(main())
