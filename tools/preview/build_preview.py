#!/usr/bin/env python3
"""Build an ISOLATED PREVIEW copy of site/ (site/ itself is never modified).

The preview must never touch production systems:
  * Production analytics disabled: the Google tag loader is removed and an inline gtag/dataLayer
    block is neutralised; `window['ga-disable-<ID>']=true` is injected first as a second safety
    net, and `window.gtag` becomes a no-op.
  * Netlify Forms disabled: `data-netlify` / `netlify-honeypot` / `netlify` attributes removed and
    form actions pointed at `#preview-form-disabled`, so a preview never registers or receives
    production form submissions.
  * Not indexable: <meta name="robots" content="noindex,nofollow"> in every page, robots.txt
    Disallow: /, and a Netlify `_headers` file with X-Robots-Tag (if ever hosted on Netlify).
  * Visible marker: a small fixed "PREVIEW — not production" banner.
  * `_redirects` is kept unchanged, so routing behaves like production.

Usage: python3 -I tools/preview/build_preview.py [site_dir] [out_dir]   (default: site dist/preview)
Then: python3 -I tools/preview/build_preview.py --verify dist/preview
"""
import re, shutil, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
GA_IDS = ['G-5ES3486Y57']
BANNER = ('<div id="ak-preview-banner" style="position:fixed;z-index:2147483647;left:8px;bottom:8px;'
          'padding:4px 10px;border-radius:6px;background:#c9ab73;color:#061126;font:600 12px/1.4 system-ui,sans-serif;'
          'pointer-events:none">PREVIEW — not production · analytics &amp; forms disabled</div>')
HEAD_INJECT = ('<meta name="robots" content="noindex,nofollow">'
               '<script>' + ''.join(f"window['ga-disable-{i}']=true;" for i in GA_IDS) +
               'window.dataLayer=[];window.gtag=function(){};</script>')


def transform(html: str) -> str:
    # 1) remove Google tag loader scripts
    html = re.sub(r'<script[^>]*src=["\']https://www\.googletagmanager\.com/[^"\']*["\'][^>]*>\s*</script>', '', html, flags=re.I)
    # 2) neutralise inline gtag config blocks (keep the element so line structure stays similar)
    html = re.sub(r'(<script[^>]*>)([^<]*?gtag\(\s*["\']config["\'][^<]*?)(</script>)', r'\1/* analytics disabled in preview */\3', html, flags=re.I | re.S)
    # 3) inject robots + GA kill switch right after <head ...>
    html = re.sub(r'(<head[^>]*>)', r'\1' + HEAD_INJECT.replace('\\', '\\\\'), html, count=1, flags=re.I)
    # 4) disable Netlify Forms registration/submission
    def form(m):
        tag = re.sub(r'\s(?:data-netlify|netlify-honeypot|netlify)(?:=(?:"[^"]*"|\'[^\']*\'|[^\s>]+))?', '', m.group(0), flags=re.I)
        tag = re.sub(r'\saction=(?:"[^"]*"|\'[^\']*\')', '', tag, flags=re.I)
        return tag[:-1] + ' action="#preview-form-disabled">'
    html = re.sub(r'<form\b[^>]*>', form, html, flags=re.I)
    # 5) visible marker before </body>
    html = re.sub(r'(</body>)', BANNER + r'\1', html, count=1, flags=re.I)
    return html


def build(src: Path, out: Path):
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out)
    n = 0
    for fp in out.rglob('*.html'):
        fp.write_text(transform(fp.read_text(encoding='utf-8')), encoding='utf-8'); n += 1
    (out / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    (out / '_headers').write_text('/*\n  X-Robots-Tag: noindex, nofollow\n  Referrer-Policy: no-referrer\n')
    print(f'preview built: {out} ({n} HTML pages transformed)')


def verify(out: Path) -> int:
    fails = []
    pages = list(out.rglob('*.html'))
    for fp in pages:
        t = fp.read_text(encoding='utf-8')
        rel = fp.relative_to(out)
        if re.search(r'googletagmanager\.com', t): fails.append(f'{rel}: Google tag loader present')
        if re.search(r'gtag\(\s*["\']config', t): fails.append(f'{rel}: gtag config present')
        if re.search(r'\b(data-netlify|netlify-honeypot)\b', t): fails.append(f'{rel}: Netlify Forms attribute present')
        if 'noindex,nofollow' not in t: fails.append(f'{rel}: robots noindex missing')
        if 'ak-preview-banner' not in t: fails.append(f'{rel}: preview banner missing')
        for gid in GA_IDS:
            if t.count(gid) != 1: fails.append(f'{rel}: {gid} appears {t.count(gid)}x (expected only the disable flag)')
    if 'Disallow: /' not in (out / 'robots.txt').read_text(): fails.append('robots.txt allows crawling')
    if not (out / '_redirects').exists(): fails.append('_redirects missing (routing would differ)')
    cats = {}
    for f in fails:
        k = f.split(': ', 1)[-1]; cats[k] = cats.get(k, 0) + 1
    print(f'preview verification: {len(pages)} pages, {len(fails)} failures' + ''.join(f'\n  [{n}x] {k}' for k, n in sorted(cats.items())))
    for f in fails[:40]: print('  FAIL', f)
    return 1 if fails else 0


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--verify':
        sys.exit(verify(Path(sys.argv[2] if len(sys.argv) > 2 else REPO / 'dist/preview')))
    src = Path(sys.argv[1]) if len(sys.argv) > 1 else REPO / 'site'
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else REPO / 'dist/preview'
    build(src, out)
    sys.exit(verify(out))
