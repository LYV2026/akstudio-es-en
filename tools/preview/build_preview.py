#!/usr/bin/env python3
"""Build an ISOLATED PREVIEW copy of site/ (site/ itself is never modified).

The preview must never touch production systems. Layers, each independently enforced:
  1. Analytics removed: Google tag loader deleted, inline gtag config neutralised,
     `window['ga-disable-<ID>']=true`, `gtag` a no-op.
  2. Content-Security-Policy (meta + _headers): connect-src 'self', form-action 'none',
     worker-src 'none', frame-src 'none', object-src 'none'; scripts/styles/fonts only from self
     and the reviewed font origins. Any external API, analytics or CRM call is refused by the
     browser even if a script tries.
  3. Runtime guard (first script in <head>): blocks every form submission path (submit button,
     Enter key, form.submit(), requestSubmit(), synthetic submit events), non-GET or cross-origin
     fetch/XHR, sendBeacon, WebSocket, EventSource and service-worker registration; each attempt
     is recorded in window.__akPreviewBlocked for tests.
  4. Netlify Forms attributes removed and actions pointed to `#preview-form-disabled`.
  5. Not indexable: robots meta noindex, robots.txt Disallow: /, X-Robots-Tag header.
  6. Visible "PREVIEW — not production" banner. `_redirects` kept so routing matches production.

Output-directory safety: the builder refuses an output directory that is, contains, or is inside
the source, the repository root or site/, and only replaces an existing directory that carries its
own marker file (.ak-preview-build).

Usage: python3 -I tools/preview/build_preview.py [site_dir] [out_dir]   (default: site dist/preview)
       python3 -I tools/preview/build_preview.py --verify dist/preview
"""
import re, shutil, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MARKER = '.ak-preview-build'
GA_IDS = ['G-5ES3486Y57']
FONT_CSS = 'https://fonts.googleapis.com'
FONT_FILES = 'https://fonts.gstatic.com'
CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' " + FONT_CSS +
       "; font-src 'self' data: " + FONT_FILES + "; img-src 'self' data: blob:; media-src 'self' blob:; "
       "connect-src 'self'; form-action 'none'; worker-src 'none'; frame-src 'none'; object-src 'none'; "
       "manifest-src 'self'; base-uri 'self'")
# Endpoints that must never appear in a preview build (production analytics, Netlify, CRM / backends)
DENY_ENDPOINTS = [r'googletagmanager\.com', r'google-analytics\.com', r'analytics\.google\.com',
                  r'doubleclick\.net', r'\.supabase\.co', r'script\.google(usercontent)?\.com',
                  r'api\.web3forms\.com', r'formspree\.io', r'api\.netlify\.com', r'/\.netlify/functions',
                  r'hooks\.zapier\.com', r'hook\.[a-z0-9]+\.make\.com', r'sheets\.googleapis\.com']
GUARD_JS = r"""(function(){var O=location.origin,B=window.__akPreviewBlocked=[];
function x(u){try{return new URL(u,location.href).origin!==O}catch(e){return true}}
function L(k,u){B.push(k+' '+(u||''));try{console.warn('[preview] blocked '+k+' '+(u||''))}catch(e){}}
document.addEventListener('submit',function(e){e.preventDefault();e.stopImmediatePropagation();L('submit',e.target&&e.target.getAttribute('name'))},true);
var F=HTMLFormElement.prototype;F.submit=function(){L('form.submit',this.getAttribute('name'))};F.requestSubmit=function(){L('form.requestSubmit',this.getAttribute('name'))};
var f=window.fetch;if(f)window.fetch=function(i,o){var u=typeof i==='string'?i:(i&&i.url)||String(i),m=String((o&&o.method)||(i&&i.method)||'GET').toUpperCase();if(x(u)||m!=='GET'){L('fetch '+m,u);return Promise.reject(new TypeError('blocked in preview'))}return f.apply(this,arguments)};
var xo=XMLHttpRequest.prototype.open;XMLHttpRequest.prototype.open=function(m,u){if(x(u)||String(m).toUpperCase()!=='GET'){L('xhr '+m,u);throw new Error('blocked in preview')}return xo.apply(this,arguments)};
if(navigator.sendBeacon)navigator.sendBeacon=function(u){L('beacon',u);return false};
window.WebSocket=function(u){L('websocket',u);throw new Error('blocked in preview')};
window.EventSource=function(u){L('eventsource',u);throw new Error('blocked in preview')};
try{if(navigator.serviceWorker)Object.defineProperty(navigator.serviceWorker,'register',{value:function(u){L('serviceWorker.register',u);return Promise.reject(new Error('blocked in preview'))}})}catch(e){}
})();"""
BANNER = ('<div id="ak-preview-banner" style="position:fixed;z-index:2147483647;left:8px;bottom:8px;'
          'padding:4px 10px;border-radius:6px;background:#c9ab73;color:#061126;font:600 12px/1.4 system-ui,sans-serif;'
          'pointer-events:none">PREVIEW — not production · analytics &amp; forms disabled</div>')
HEAD_INJECT = (f'<meta http-equiv="Content-Security-Policy" content="{CSP}">'
               '<meta name="robots" content="noindex,nofollow">'
               '<script id="ak-preview-guard">' + ''.join(f"window['ga-disable-{i}']=true;" for i in GA_IDS) +
               'window.dataLayer=[];window.gtag=function(){};' + GUARD_JS + '</script>')


def transform(html: str) -> str:
    html = re.sub(r'<script[^>]*src=["\']https://www\.googletagmanager\.com/[^"\']*["\'][^>]*>\s*</script>', '', html, flags=re.I)
    html = re.sub(r'(<script[^>]*>)([^<]*?gtag\(\s*["\']config["\'][^<]*?)(</script>)', r'\1/* analytics disabled in preview */\3', html, flags=re.I | re.S)
    html = re.sub(r'(<head[^>]*>)', lambda m: m.group(1) + HEAD_INJECT, html, count=1, flags=re.I)

    def form(m):
        tag = re.sub(r'\s(?:data-netlify|netlify-honeypot|netlify)(?:=(?:"[^"]*"|\'[^\']*\'|[^\s>]+))?', '', m.group(0), flags=re.I)
        tag = re.sub(r'\saction=(?:"[^"]*"|\'[^\']*\'|[^\s>]+)', '', tag, flags=re.I)
        return tag[:-1] + ' action="#preview-form-disabled">'
    html = re.sub(r'<form\b[^>]*>', form, html, flags=re.I)
    html = re.sub(r'(</body>)', BANNER + r'\1', html, count=1, flags=re.I)
    return html


def check_paths(src: Path, out: Path):
    """Refuse any output location that could overwrite or delete the source or the repository."""
    src, out = src.resolve(), out.resolve()
    protected = [src, REPO, REPO / 'site', REPO / '.git']
    for p in protected:
        if out == p or p.is_relative_to(out) or out.is_relative_to(p) and p != REPO:
            raise SystemExit(f'refusing output {out}: overlaps protected path {p}')
    if out == Path(out.anchor) or out == Path.home():
        raise SystemExit(f'refusing output {out}: filesystem root or home directory')
    if out.exists() and any(out.iterdir()) and not (out / MARKER).is_file():
        raise SystemExit(f'refusing to replace {out}: not empty and not a preview build (no {MARKER})')
    if out.exists() and not out.is_dir():
        raise SystemExit(f'refusing output {out}: exists and is not a directory')


def build(src: Path, out: Path):
    check_paths(src, out)
    if out.exists():
        shutil.rmtree(out)
    shutil.copytree(src, out)
    (out / MARKER).write_text('generated by tools/preview/build_preview.py; safe to delete\n')
    n = 0
    for fp in out.rglob('*.html'):
        fp.write_text(transform(fp.read_text(encoding='utf-8')), encoding='utf-8'); n += 1
    (out / 'robots.txt').write_text('User-agent: *\nDisallow: /\n')
    (out / '_headers').write_text('/*\n  X-Robots-Tag: noindex, nofollow\n  Referrer-Policy: no-referrer\n'
                                  f'  Content-Security-Policy: {CSP}\n  Permissions-Policy: interest-cohort=()\n')
    print(f'preview built: {out} ({n} HTML pages transformed)')


def verify(out: Path) -> int:
    fails = []
    pages = list(out.rglob('*.html'))
    for fp in pages:
        t = fp.read_text(encoding='utf-8')
        rel = fp.relative_to(out)
        head = t[:t.lower().find('</head>')] if '</head>' in t.lower() else t
        if re.search(r'googletagmanager\.com', t): fails.append(f'{rel}: Google tag loader present')
        if re.search(r'gtag\(\s*["\']config', t): fails.append(f'{rel}: gtag config present')
        if re.search(r'\b(data-netlify|netlify-honeypot)\b', t): fails.append(f'{rel}: Netlify Forms attribute present')
        if 'noindex,nofollow' not in t: fails.append(f'{rel}: robots noindex missing')
        if 'ak-preview-banner' not in t: fails.append(f'{rel}: preview banner missing')
        if f'content="{CSP}"' not in head: fails.append(f'{rel}: Content-Security-Policy meta missing')
        first_script = re.search(r'<script\b[^>]*>', head, flags=re.I)
        if not first_script or 'ak-preview-guard' not in first_script.group(0): fails.append(f'{rel}: runtime guard is not the first script')
        for fm in re.finditer(r'<form\b[^>]*>', t, flags=re.I):
            if 'action="#preview-form-disabled"' not in fm.group(0): fails.append(f'{rel}: form action not disabled')
        for gid in GA_IDS:
            if t.count(gid) != 1: fails.append(f'{rel}: {gid} appears {t.count(gid)}x (expected only the disable flag)')
    for fp in out.rglob('*'):
        if fp.is_file() and fp.suffix.lower() in ('.html', '.js', '.css', '.json', '.txt', '.xml', '.webmanifest'):
            t = fp.read_text(encoding='utf-8', errors='replace')
            for rx in DENY_ENDPOINTS:
                if re.search(rx, t): fails.append(f'{fp.relative_to(out)}: production endpoint {rx}')
    if 'Disallow: /' not in (out / 'robots.txt').read_text(): fails.append('robots.txt allows crawling')
    if not (out / '_redirects').exists(): fails.append('_redirects missing (routing would differ)')
    hdr = (out / '_headers').read_text() if (out / '_headers').exists() else ''
    if 'X-Robots-Tag: noindex' not in hdr or "form-action 'none'" not in hdr: fails.append('_headers missing noindex/CSP')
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
