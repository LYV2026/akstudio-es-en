#!/usr/bin/env python3
"""Route regression checks for the akstudio.es baseline (read-only HTTP GETs).

Checks against a base URL (local preview or a deploy preview):
  * every page route in live_reference.tsv returns 200 and (optionally) byte-identical HTML
  * Guanacaste routing fix (2026-11-19): ES with and without trailing slash serve the full guide (200,
    no meta-refresh, correct canonical); EN/RU no-slash -> 301 to trailing slash
  * regional trailing-slash 301s, .html -> clean-URL 301s, 404s
  * Netlify form schema (akstudio-contact) present with the exact field names on all 6 pages

Usage:
  python3 -I tools/baseline/netlify_like_server.py site 8899 &      # local preview
  python3 -I tools/baseline/check_routes.py http://127.0.0.1:8899 [--fingerprints]
Exit code 0 = all pass.
"""
import hashlib, json, re, sys, urllib.request, urllib.error
from html.parser import HTMLParser
from pathlib import Path

HERE = Path(__file__).resolve().parent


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


class Page(HTMLParser):
    def __init__(self):
        super().__init__(); self.h1 = None; self._in_h1 = False; self.canonical = None; self.forms = []; self._form = None

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'h1' and self.h1 is None:
            self._in_h1 = True; self.h1 = ''
        if tag == 'link' and a.get('rel') == 'canonical':
            self.canonical = a.get('href')
        if tag == 'form':
            self._form = {'name': a.get('name'), 'fields': []}; self.forms.append(self._form)
        if tag in ('input', 'select', 'textarea') and self._form is not None and a.get('name'):
            self._form['fields'].append(a['name'])

    def handle_endtag(self, tag):
        if tag == 'h1':
            self._in_h1 = False
        if tag == 'form':
            self._form = None

    def handle_data(self, d):
        if self._in_h1:
            self.h1 += d


def parse(body):
    p = Page(); p.feed(body.decode('utf-8', 'replace')); p.h1 = (p.h1 or '').strip(); return p


def main():
    base = sys.argv[1]
    fingerprints = '--fingerprints' in sys.argv
    cases = json.loads((HERE / 'route_cases.json').read_text(encoding='utf-8'))
    fails, passes = [], 0

    def check(cond, msg):
        nonlocal passes
        if cond:
            passes += 1
        else:
            fails.append(msg)

    # 1. reference pages
    for line in (HERE / 'live_reference.tsv').read_text().splitlines():
        if not line.startswith('P\t'):
            continue
        _, path, _, _, h = line.split('\t')
        st, _, body = get(base, path)
        check(st == 200, f'{path}: expected 200, got {st}')
        if fingerprints and st == 200:
            check(hashlib.sha256(body).hexdigest()[:16] == h, f'{path}: bytes differ from live fingerprint')

    # 2. redirect / status cases
    for group in ('guanacaste', 'regional_trailing_slash', 'html_to_clean_301', 'not_found'):
        for c in cases[group]:
            st, hdr, body = get(base, c['path'])
            check(st == c['status'], f"[{group}] {c['path']}: expected {c['status']}, got {st}")
            if 'location' in c:
                loc = re.sub(r'^https?://[^/]+', '', hdr.get('Location', '') or '')
                check(loc == c['location'], f"[{group}] {c['path']}: expected Location {c['location']}, got {loc}")
            if c.get('status') == 200:
                p = parse(body)
                if 'h1' in c:
                    check(p.h1.startswith(c['h1']), f"[{group}] {c['path']}: H1 '{p.h1[:40]}' does not start with '{c['h1']}'")
                if 'canonical' in c:
                    check(p.canonical == c['canonical'], f"[{group}] {c['path']}: canonical {p.canonical}")
                if c.get('no_meta_refresh'):
                    check(not re.search(rb'http-equiv\s*=\s*["\']?refresh', body, re.I), f"[{group}] {c['path']}: meta-refresh present (pre-2026-11-19 regression)")

    # 3. forms
    f = cases['forms']
    for path in f['pages']:
        st, _, body = get(base, path)
        forms = [x for x in parse(body).forms if x['name'] == f['name']]
        check(len(forms) == 1, f'{path}: expected one form {f["name"]}, found {len(forms)}')
        if forms:
            check(forms[0]['fields'] == f['fields'], f'{path}: form fields {forms[0]["fields"]}')

    print(f'{passes} checks passed, {len(fails)} failed')
    for m in fails:
        print('  FAIL', m)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
