#!/usr/bin/env python3
"""
Emulates the two Netlify deploy-time HTML post-processing steps observed on akstudio.es,
to prove that ZIP-vs-live HTML differences are platform transformations, not content drift:

 1. Pretty URLs: local links to *.html in <a href> and <form action> are rewritten to
    root-absolute extensionless URLs (index.html -> directory), and the rewritten tag is
    re-serialized with single-quoted attributes.
 2. Netlify Forms registration: `data-netlify` and `netlify-honeypot` attributes are removed
    from <form> (the form is registered server-side at deploy).

Usage: python3 -I netlify_postprocess_emulator.py <site_root> <live_reference.tsv>
Prints, for every reference HTML route whose ZIP file differs from live, whether the emulated
output matches the live SHA-256 prefix exactly.
"""
import hashlib, re, sys
from pathlib import Path, PurePosixPath
import posixpath

ATTR_RX = re.compile(r'''([^\s=/>]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+)))?''')
TAG_RX = re.compile(r'<(a|form)\b([^>]*)>', re.I)


def pretty(url: str, page_rel: str):
    """Return rewritten URL or None if Netlify would not touch it."""
    if re.match(r'^[a-z][a-z0-9+.-]*:|^//|^#', url, re.I):
        return None
    path, sep, frag = url.partition('#')
    path, qsep, query = path.partition('?')
    if not path.endswith('.html'):
        return None
    base = posixpath.dirname('/' + page_rel)
    absolute = posixpath.normpath(posixpath.join(base, path)) if not path.startswith('/') else path
    if absolute.endswith('/index.html'):
        absolute = absolute[: -len('index.html')]
    elif absolute == 'index.html':
        absolute = '/'
    else:
        absolute = absolute[: -len('.html')]
    return absolute + (qsep + query if qsep else '') + (sep + frag if sep else '')


def rewrite_tag(m, page_rel):
    name, attrs_src = m.group(1), m.group(2)
    attrs = [(a.group(1), a.group(2) if a.group(2) is not None else a.group(3) if a.group(3) is not None else a.group(4))
             for a in ATTR_RX.finditer(attrs_src)]
    changed = False
    out = []
    for k, v in attrs:
        kl = k.lower()
        if name.lower() == 'form' and kl in ('data-netlify', 'netlify-honeypot', 'netlify'):
            changed = True
            continue
        if v is not None and ((name.lower() == 'a' and kl == 'href') or (name.lower() == 'form' and kl == 'action')):
            nv = pretty(v, page_rel)
            if nv is not None:
                v, changed = nv, True
        out.append((k, v))
    if not changed:
        return m.group(0)
    ser = ''.join(f" {k}='{v}'" if v is not None else f' {k}' for k, v in out)
    return f'<{name}{ser}>'


def emulate(html: str, page_rel: str) -> str:
    return TAG_RX.sub(lambda m: rewrite_tag(m, page_rel), html)


def route_files(route):
    r = route.lstrip('/')
    if route.endswith('/'):
        return [r + 'index.html']
    if PurePosixPath(r).suffix:
        return [r]
    return [r + '.html', r + '/index.html']


def main():
    root, ref = Path(sys.argv[1]), Path(sys.argv[2])
    total = matched = 0
    rows = []
    for line in ref.read_text().splitlines():
        if not line.startswith('P\t'):
            continue
        _, route, _, size, h = line.split('\t')
        f = next((c for c in route_files(route) if (root / c).exists()), None)
        if not f or not f.endswith('.html'):
            continue
        raw = (root / f).read_bytes()
        if hashlib.sha256(raw).hexdigest()[:16] == h:
            continue  # already identical
        total += 1
        em = emulate(raw.decode('utf-8'), f).encode('utf-8')
        ok = hashlib.sha256(em).hexdigest()[:16] == h
        matched += ok
        rows.append((route, f, len(raw), int(size), len(em), 'MATCH' if ok else 'NO MATCH'))
    for r in rows:
        print('  {:<32} {:<28} zip={:>6} live={:>6} emulated={:>6}  {}'.format(*r))
    print(f'\n{matched}/{total} differing HTML routes reproduce the live bytes exactly after emulation')
    return 0 if matched == total else 1


if __name__ == '__main__':
    sys.exit(main())
