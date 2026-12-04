#!/usr/bin/env python3
"""Run every QA gate the same way locally and in CI, and report which checks ran in which mode.

Mode is decided automatically:
  baseline  site/ is byte-identical to baseline/MANIFEST.sha256 -> the 196 historical route cases run
            with byte fingerprints (and must number exactly 196), publish dir must equal the manifest
  redesign  site/ differs -> fingerprints are not applicable; the behavioural route cases still run and
            content preservation is enforced by the content inventory + change register, SEO/i18n,
            links/redirects/anchors, browser and preview-isolation gates
Writes <out>/MODE_REPORT.md and <out>/gates.json. Nothing is deployed; servers are local only.

Usage: python3 -I tools/qa/run_gates.py [--site site] [--out qa-out/public] [--preview-out dist/preview] [--no-browser] [--selftest]
"""
import json, socket, subprocess, sys, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = [sys.executable, '-I']


def arg(k, d=None):
    return sys.argv[sys.argv.index(k) + 1] if k in sys.argv else d


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


def serve(root):
    port = free_port()
    proc = subprocess.Popen(PY + [str(REPO / 'tools/baseline/netlify_like_server.py'), str(root), str(port)],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(50):
        try:
            socket.create_connection(('127.0.0.1', port), timeout=0.2).close(); break
        except OSError:
            time.sleep(0.1)
    return proc, f'http://127.0.0.1:{port}'


def baseline_mode(site):
    for line in (REPO / 'baseline/MANIFEST.sha256').read_text().splitlines():
        h, p = line.split('  ', 1)
        fp = site / p
        if not fp.exists() or __import__('hashlib').sha256(fp.read_bytes()).hexdigest() != h:
            return False
    listed = {l.split('  ', 1)[1] for l in (REPO / 'baseline/MANIFEST.sha256').read_text().splitlines()}
    return all(p.relative_to(site).as_posix() in listed for p in site.rglob('*') if p.is_file())


# gate: (name, what it protects, runs in baseline, runs in redesign)
MATRIX = [
    ('guards', 'secrets (tree + history), forbidden files, third-party origins, immutable evidence, CI policy, lockfiles', True, True),
    ('routes-fingerprints', '196 historical cases incl. byte fingerprints of every production route', True, False),
    ('routes-behaviour', 'historical status/redirect/Guanacaste/404/form cases (no byte fingerprints)', False, True),
    ('seo-i18n', 'canonical, hreflang, sitemap, robots, lang, titles; new pages auto-discovered', True, True),
    ('links', 'redirect destinations, internal link targets, anchors', True, True),
    ('content', 'content inventory vs change register (pages, languages, files, media, articles, tools, forms)', True, True),
    ('portfolio', 'portfolio items match the status register; no built status without owner confirmation', True, True),
    ('browser', 'assets, links, forms, responsive, accessibility, performance on all discovered pages', True, True),
    ('preview-build', 'preview transformation (analytics/forms off, CSP, guard, noindex) + safe output dir', True, True),
    ('preview-isolation', 'runtime network isolation and form-submission blocking in Chromium', True, True),
    ('publish-dir', 'site/ is a valid sanitized publish directory (byte-identical to manifest in baseline mode)', True, True),
    ('selftest', 'every gate fails on injected regressions', True, True),
]


def main():
    out = Path(arg('--out', 'qa-out/public')); out.mkdir(parents=True, exist_ok=True)
    browser = '--no-browser' not in sys.argv
    rel = lambda p: Path(p).resolve().relative_to(REPO) if Path(p).resolve().is_relative_to(REPO) else Path(p).resolve()
    site = rel(arg('--site', 'site'))
    preview = rel(arg('--preview-out', 'dist/preview'))
    mode = 'baseline' if baseline_mode(REPO / site) else 'redesign'
    results = {}

    def gate(name, cmd):
        t = time.time()
        r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
        txt = (r.stdout + r.stderr).strip()
        summary = next((l for l in txt.splitlines() if l and not l.startswith(' ')), '')
        results[name] = {'ok': r.returncode == 0, 'rc': r.returncode, 'summary': summary, 'seconds': round(time.time() - t, 1)}
        print(f'\n=== {name}: {"PASS" if r.returncode == 0 else "FAIL"} ({results[name]["seconds"]}s)\n{txt[-6000:]}', flush=True)
        return r.returncode == 0, txt

    print(f'QA mode: {mode}')
    sp, base = serve(REPO / site)
    pp = None
    try:
        gate('guards', PY + ['tools/qa/guard_check.py', '--history'])
        if mode == 'baseline':
            ok, txt = gate('routes-fingerprints', PY + ['tools/baseline/check_routes.py', base, '--fingerprints'])
            if ok and '196 checks passed, 0 failed' not in txt:
                results['routes-fingerprints'].update(ok=False, summary='expected exactly 196 historical checks: ' + results['routes-fingerprints']['summary'])
        else:
            gate('routes-behaviour', PY + ['tools/baseline/check_routes.py', base])
        gate('seo-i18n', PY + ['tools/qa/seo_i18n_check.py', base, '--site', str(site)])
        gate('links', PY + ['tools/qa/links_check.py', base, '--site', str(site)])
        gate('content', PY + ['tools/qa/content_inventory.py', '--site', str(site)])
        gate('portfolio', PY + ['tools/qa/portfolio_status_check.py', '--site', str(site)])
        if browser:
            gate('browser', ['node', 'tools/qa/browser_check.js', base, '--site', str(site), '--out', str(out)])
        ok, _ = gate('preview-build', PY + ['tools/preview/build_preview.py', str(site), str(preview)])
        if ok and browser:
            pp, pbase = serve(REPO / preview)
            gate('preview-isolation', ['node', 'tools/qa/preview_isolation_test.js', pbase, '--site', str(preview), '--out', str(out)])
        gate('publish-dir', PY + ['tools/release/verify_publish_dir.py', str(site)] + (['--baseline'] if mode == 'baseline' else []))
        if '--selftest' in sys.argv:
            gate('selftest', PY + ['tools/qa/selftest.py'] + (['--browser'] if browser else []))
    finally:
        sp.terminate()
        if pp: pp.terminate()

    rows = ['| Gate | Protects | Baseline mode | Redesign mode | This run |', '|---|---|---|---|---|']
    for name, what, b, r in MATRIX:
        res = results.get(name)
        this = 'not applicable in this mode' if not (b if mode == 'baseline' else r) else ('skipped (option)' if not res else ('PASS' if res['ok'] else 'FAIL') + f' · {res["summary"]}')
        rows.append(f'| {name} | {what} | {"yes" if b else "no"} | {"yes" if r else "no"} | {this.replace("|", "/")} |')
    report = (f'# QA mode report\n\nMode: **{mode}** ({"site/ byte-identical to the production manifest" if mode == "baseline" else "site/ differs from the production manifest; byte fingerprints not applicable"})\n\n'
              + '\n'.join(rows) + '\n\nIn redesign mode the byte-fingerprint subset of the 196 historical cases cannot apply; the historical behaviour cases still run '
              'and content preservation is enforced by the content inventory and change register.\n')
    (out / 'MODE_REPORT.md').write_text(report)
    (out / 'gates.json').write_text(json.dumps({'mode': mode, 'results': results}, indent=1))
    failed = [k for k, v in results.items() if not v['ok']]
    print('\n' + report)
    print('ALL QA GATES PASSED' if not failed else f'QA GATES FAILED: {", ".join(failed)}')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
