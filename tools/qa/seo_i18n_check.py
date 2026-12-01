#!/usr/bin/env python3
"""SEO + multilingual regression check for akstudio.es (read-only HTTP GETs against a preview).

For every reference route and every sitemap URL it records: status, <html lang>, title, meta
description, canonical, meta robots, hreflang map, first H1, og:url, JSON-LD @types, GA presence.

Invariants (each violation is an "issue" with a stable id):
  robots.txt allows crawling and declares the sitemap · every sitemap URL returns 200, is indexable
  and is its own canonical · page language matches the URL prefix (/en/ en, /ru/ ru, else es) ·
  hreflang targets return 200 and are reciprocal · title/description/canonical present ·
  canonical targets resolve · no duplicate titles across different canonical pages.

Baselines (tools/qa/baselines/): seo_snapshot.json (per-route fields) and seo_known_issues.json
(issues already present in production at baseline 10fe075). The check FAILS on any NEW issue or any
snapshot change; resolved issues are reported. Intentional changes: re-run with --update and
commit the new baselines in the same change, with the reason in the commit message.

Routes come from tools/qa/discover_routes.py (site HTML files + sitemap + historical reference), so
new pages are checked automatically: they must satisfy every invariant, and are reported as new
routes (not failures) until the baseline is updated. Removed or changed routes fail.

Usage: python3 -I tools/qa/seo_i18n_check.py http://127.0.0.1:8899 [--site site] [--update]
"""
import json, re, sys, urllib.request, urllib.error
sys.path.insert(0, __import__('os').path.dirname(__file__))
from discover_routes import discover  # noqa: E402
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
BASE_DIR = HERE / 'baselines'
PROD = 'https://akstudio.es'


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


OPENER = urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({}))


def get(base, path):
    try:
        r = OPENER.open(base.rstrip('/') + path, timeout=20)
        return r.status, r.headers, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read()


class Meta(HTMLParser):
    def __init__(self):
        super().__init__()
        self.d = {'lang': None, 'title': None, 'description': None, 'canonical': None, 'robots': None,
                  'hreflang': {}, 'h1': None, 'og_url': None, 'jsonld_types': [], 'ga': False}
        self._t = None; self._buf = ''; self._ld = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        if tag == 'html':
            self.d['lang'] = a.get('lang')
        elif tag == 'title' and self.d['title'] is None:
            self._t = 'title'; self._buf = ''
        elif tag == 'h1' and self.d['h1'] is None:
            self._t = 'h1'; self._buf = ''
        elif tag == 'meta':
            n = (a.get('name') or a.get('property') or '').lower()
            if n == 'description': self.d['description'] = a.get('content', '').strip()
            if n == 'robots': self.d['robots'] = a.get('content', '').strip().replace(' ', '')
            if n == 'og:url': self.d['og_url'] = a.get('content')
        elif tag == 'link':
            rel = a.get('rel', '').lower()
            if rel == 'canonical': self.d['canonical'] = a.get('href')
            if rel == 'alternate' and a.get('hreflang'): self.d['hreflang'][a['hreflang']] = a.get('href')
        elif tag == 'script':
            if a.get('type') == 'application/ld+json': self._ld = True; self._buf = ''
            if 'googletagmanager.com/gtag' in a.get('src', ''): self.d['ga'] = True

    def handle_endtag(self, tag):
        if self._t == tag:
            self.d[tag] = re.sub(r'\s+', ' ', self._buf).strip(); self._t = None
        if tag == 'script' and self._ld:
            self._ld = False
            try:
                j = json.loads(self._buf)
                for x in (j if isinstance(j, list) else [j]):
                    t = x.get('@type'); self.d['jsonld_types'] += t if isinstance(t, list) else [t]
            except Exception:
                self.d['jsonld_types'].append('INVALID_JSON')

    def handle_data(self, data):
        if self._t or self._ld:
            self._buf += data


def to_path(url):
    if not url:
        return None
    u = urlsplit(url)
    if u.netloc and u.netloc not in ('akstudio.es', 'www.akstudio.es'):
        return None
    return u.path or '/'


def expected_lang(path):
    return 'en' if path.startswith('/en/') else 'ru' if path.startswith('/ru/') else 'es'


def main():
    base = sys.argv[1]; update = '--update' in sys.argv
    site = Path(sys.argv[sys.argv.index('--site') + 1]) if '--site' in sys.argv else REPO / 'site'
    routes = [r['path'] for r in discover(site)]
    issues = set()

    st, _, robots = get(base, '/robots.txt')
    robots = robots.decode('utf-8', 'replace')
    if st != 200: issues.add('robots:missing')
    if not re.search(r'(?im)^sitemap:\s*https://akstudio\.es/sitemap\.xml\s*$', robots): issues.add('robots:no-sitemap-line')
    if re.search(r'(?im)^disallow:\s*/\s*$', robots): issues.add('robots:disallow-all')

    st, _, sm = get(base, '/sitemap.xml')
    locs = re.findall(r'<loc>\s*([^<\s]+)\s*</loc>', sm.decode('utf-8', 'replace')) if st == 200 else []
    if st != 200 or not locs: issues.add('sitemap:missing-or-empty')
    sitemap_paths = [to_path(l) for l in locs]

    snap = {}
    for path in sorted(set(routes) | set(p for p in sitemap_paths if p)):
        st, _, body = get(base, path)
        m = Meta(); m.feed(body.decode('utf-8', 'replace')) if st == 200 else None
        d = dict(m.d, status=st)
        snap[path] = d
        if st != 200:
            issues.add(f'status:{path}:{st}'); continue
        if d['robots'] and 'noindex' in d['robots'] and path not in ('/gracias', '/404'):
            if path in sitemap_paths: issues.add(f'sitemap-noindex:{path}')
        if d['lang'] != expected_lang(path): issues.add(f'lang-mismatch:{path}:{d["lang"]}')
        for k in ('title', 'description', 'canonical'):
            if not d[k] and path not in ('/404', '/gracias'): issues.add(f'missing-{k}:{path}')

    # cross-page invariants
    for path, d in snap.items():
        if d['status'] != 200:
            continue
        cpath = to_path(d['canonical'])
        if d['canonical'] and (cpath is None or snap.get(cpath, {}).get('status', get(base, cpath)[0]) != 200):
            issues.add(f'canonical-unresolved:{path}')
        for lang, href in d['hreflang'].items():
            tp = to_path(href)
            if tp is None:
                issues.add(f'hreflang-external:{path}:{lang}'); continue
            tst = snap.get(tp, {}).get('status') or get(base, tp)[0]
            if tst != 200:
                issues.add(f'hreflang-target-not-200:{path}:{lang}->{tp}:{tst}'); continue
            if lang != 'x-default' and tp in snap:
                back = {to_path(h) for h in snap[tp]['hreflang'].values()}
                own = {path, cpath}
                if not back & own:
                    issues.add(f'hreflang-not-reciprocal:{path}:{lang}->{tp}')
    for sp in sitemap_paths:
        d = snap.get(sp)
        if not d or d['status'] != 200:
            issues.add(f'sitemap-url-not-200:{sp}')
        elif to_path(d['canonical']) not in (sp, None) and d['canonical']:
            issues.add(f'sitemap-url-not-canonical:{sp}->{to_path(d["canonical"])}')
    by_title = {}
    for path, d in snap.items():
        if d.get('title') and d['status'] == 200 and path not in ('/404',):
            by_title.setdefault(d['title'], set()).add(to_path(d['canonical']) or path)
    for t, cps in by_title.items():
        if len(cps) > 1:
            issues.add('duplicate-title:' + '|'.join(sorted(cps)))

    inventory = [{'path': p, 'lang': expected_lang(p), 'status': d['status'], 'in_sitemap': p in sitemap_paths,
                  'canonical': to_path(d.get('canonical')), 'hreflang': sorted(d.get('hreflang', {}).keys())}
                 for p, d in sorted(snap.items())]

    BASE_DIR.mkdir(exist_ok=True)
    f_snap, f_iss, f_inv = BASE_DIR / 'seo_snapshot.json', BASE_DIR / 'seo_known_issues.json', BASE_DIR / 'url_inventory.json'
    if update:
        f_snap.write_text(json.dumps(snap, indent=1, ensure_ascii=False, sort_keys=True) + '\n')
        f_iss.write_text(json.dumps(sorted(issues), indent=1, ensure_ascii=False) + '\n')
        f_inv.write_text(json.dumps(inventory, indent=1, ensure_ascii=False) + '\n')
        print(f'baselines written: {len(snap)} routes, {len(issues)} known issues, {len(sitemap_paths)} sitemap URLs')
        return 0

    old_snap = json.loads(f_snap.read_text()); known = set(json.loads(f_iss.read_text()))
    new_issues = sorted(issues - known); resolved = sorted(known - issues)
    changed = []; added = sorted(set(snap) - set(old_snap))
    for p in sorted(set(snap) | set(old_snap)):
        a, b = old_snap.get(p), snap.get(p)
        if a is None:
            continue
        if a != b:
            keys = sorted(k for k in set(a or {}) | set(b or {}) if (a or {}).get(k) != (b or {}).get(k))
            changed.append(f'{p}: {", ".join(keys) if a and b else ("added" if b else "removed")}')
    print(f'SEO/i18n: {len(snap)} routes, {len(sitemap_paths)} sitemap URLs, {len(issues)} issues '
          f'({len(known & issues)} known, {len(new_issues)} NEW, {len(resolved)} resolved), {len(changed)} snapshot changes, '
          f'{len(added)} new routes')
    for p in added: print('  new route (invariants checked; add to baseline with --update)', p)
    for i in new_issues: print('  NEW ISSUE', i)
    for i in resolved: print('  resolved (update baseline)', i)
    for c in changed: print('  CHANGED', c)
    return 1 if (new_issues or changed) else 0


if __name__ == '__main__':
    sys.exit(main())
