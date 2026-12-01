#!/usr/bin/env python3
"""Local, Netlify-like static preview (LOCAL ONLY — never a deployment).
Implements: _redirects (200 rewrites, 301, force '!'), pretty URLs (x -> x.html | x/index.html),
404.html with HTTP 404, and the Netlify HTML post-processing emulation (pretty-URL link rewrite +
form attribute stripping) so the preview serves the same bytes production serves.
Usage: python3 -I netlify_like_server.py <site_root> [port]
"""
import http.server, sys, posixpath, mimetypes, re
from pathlib import Path
from urllib.parse import urlsplit, unquote
sys.path.insert(0, str(Path(__file__).parent))
from netlify_postprocess_emulator import emulate  # noqa: E402

ROOT = Path(sys.argv[1]).resolve()
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8899

RULES = []
for line in (ROOT / '_redirects').read_text().splitlines():
    parts = line.split()
    if len(parts) >= 3 and not line.lstrip().startswith('#'):
        status = parts[2]
        RULES.append((parts[0], parts[1], int(status.rstrip('!')), status.endswith('!')))


def static_file(path):
    rel = unquote(path).lstrip('/')
    cands = []
    if path.endswith('/'):
        cands.append(rel + 'index.html')
    else:
        cands += [rel, rel + '.html', rel + '/index.html']
    for c in cands:
        p = (ROOT / c).resolve()
        if str(p).startswith(str(ROOT)) and p.is_file():
            return p
    return None


class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        path = urlsplit(self.path).path
        for frm, to, status, force in RULES:
            if path == frm:
                existing = static_file(path)
                if existing and not force and status == 200:
                    break  # Netlify: non-forced rules don't shadow existing files
                if status in (301, 302):
                    self.send_response(status); self.send_header('Location', to); self.end_headers(); return
                path = to
                break
        f = static_file(path)
        code = 200
        if not f:
            f, code = ROOT / '404.html', 404
        body = f.read_bytes()
        if f.suffix == '.html':
            body = emulate(body.decode('utf-8'), f.relative_to(ROOT).as_posix()).encode('utf-8')
        ctype = (mimetypes.guess_type(f.name)[0] or 'application/octet-stream') + ('; charset=utf-8' if f.suffix in ('.html', '.css', '.js') else '')
        # HTTP Range support (browsers request video in ranges; without it Chromium aborts them)
        rng = self.headers.get('Range')
        m = re.match(r'bytes=(\d*)-(\d*)$', rng or '')
        if code == 200 and m and (m.group(1) or m.group(2)):
            total = len(body)
            if m.group(1):
                start = int(m.group(1)); end = int(m.group(2)) if m.group(2) else total - 1
            else:
                start = max(0, total - int(m.group(2))); end = total - 1
            end = min(end, total - 1)
            if start > end:
                self.send_response(416); self.send_header('Content-Range', f'bytes */{total}'); self.end_headers(); return
            body = body[start:end + 1]
            self.send_response(206)
            self.send_header('Content-Range', f'bytes {start}-{end}/{total}')
        else:
            self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('X-Robots-Tag', 'noindex')
        self.end_headers()
        if self.command != 'HEAD':
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass  # client aborted (normal for media)

    def do_HEAD(self):
        self.do_GET()


if __name__ == '__main__':
    http.server.ThreadingHTTPServer(('127.0.0.1', PORT), H).serve_forever()
