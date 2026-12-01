#!/usr/bin/env python3
"""Verify a directory BEFORE it is published to Netlify (owner action; this tool never deploys).

Modes
  sanitized  (default, the only mode allowed for publication): the folder's ROOT must be the site
             root (index.html, _redirects, robots.txt, sitemap.xml at top level; no nested site/),
             must not contain readme-claude-revision.md or any other Markdown, dotfile or forbidden
             file type, and must keep the Guanacaste forced-200 rewrites and the contact form.
             --baseline additionally requires byte-identity with baseline/MANIFEST.sha256 (141 files).
  historical (forensics only, NEVER publish): the folder must match the original production ZIP
             manifest baseline/MANIFEST.original-archive.sha256 (142 files, includes the excluded
             internal note). Exits 3 to make accidental use in a publish script fail.

Usage: python3 -I tools/release/verify_publish_dir.py DIR [--baseline] [--historical]
"""
import hashlib, importlib.util, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('guard', REPO / 'tools/qa/guard_check.py')
guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)
EXCLUDED_NOTE = 'readme-claude-revision.md'


def manifest(name):
    return {l.split('  ', 1)[1]: l.split('  ', 1)[0] for l in (REPO / 'baseline' / name).read_text().splitlines()}


def files_of(d):
    return {p.relative_to(d).as_posix(): p for p in d.rglob('*') if p.is_file()}


def compare(d, m):
    f = files_of(d); fails = []
    for rel, h in m.items():
        if rel not in f: fails.append(f'missing {rel}')
        elif hashlib.sha256(f[rel].read_bytes()).hexdigest() != h: fails.append(f'changed {rel}')
    fails += [f'unexpected {rel}' for rel in f if rel not in m]
    return fails


def sanitized(d, baseline):
    fails = []; f = files_of(d)
    for req in ('index.html', '_redirects', 'robots.txt', 'sitemap.xml', '404.html'):
        if req not in f: fails.append(f'{req} missing at the folder root (wrong publish directory?)')
    if (d / 'site').is_dir() or any(r.startswith('site/') for r in f): fails.append('nested site/ folder: publish the CONTENTS of site/, not the repository')
    for rel in f:
        name = rel.rsplit('/', 1)[-1]
        if name == EXCLUDED_NOTE: fails.append(f'{rel}: excluded internal note must never be republished')
        elif rel.endswith('.md'): fails.append(f'{rel}: Markdown file in publish directory')
        if any(part.startswith('.') for part in rel.split('/')): fails.append(f'{rel}: dotfile / hidden folder')
        fails += [f'{rel}: forbidden ({w})' for w in guard.forbidden_reasons(rel)]
    rd = (d / '_redirects').read_text() if (d / '_redirects').exists() else ''
    for rule in ('/guanacaste-inversion-boutique /guanacaste-inversion-boutique.html 200!',
                 '/guanacaste-inversion-boutique/ /guanacaste-inversion-boutique.html 200!'):
        if rule not in rd: fails.append(f'_redirects lost the Guanacaste rule: {rule}')
    idx = (d / 'contacto.html').read_text(errors='replace') if (d / 'contacto.html').exists() else ''
    if 'name="akstudio-contact"' not in idx or 'data-netlify' not in idx: fails.append('contact form or Netlify Forms registration missing in contacto.html')
    home = (d / 'index.html').read_text(errors='replace') if (d / 'index.html').exists() else ''
    if (d / '.ak-preview-build').exists() or 'ak-preview-guard' in home:
        fails.append('this is a PREVIEW build (analytics/forms disabled): never publish it to production')
    if baseline: fails += compare(d, manifest('MANIFEST.sha256'))
    return fails


if __name__ == '__main__':
    args = [a for a in sys.argv[1:] if not a.startswith('--')]
    d = Path(args[0]).resolve()
    if '--historical' in sys.argv:
        fails = compare(d, manifest('MANIFEST.original-archive.sha256'))
        print(f'historical archive check: {len(fails)} differences. FORENSICS ONLY: this content includes the excluded internal note and must NOT be published.')
        for x in fails[:40]: print('  ', x)
        sys.exit(3 if not fails else 1)
    fails = sanitized(d, '--baseline' in sys.argv)
    print(f'publish directory {args[0]}: {len(files_of(d))} files, {len(fails)} problems' + (' (byte-identical to baseline required)' if '--baseline' in sys.argv else ''))
    for x in fails[:60]: print('  FAIL', x)
    sys.exit(1 if fails else 0)
