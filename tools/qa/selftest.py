#!/usr/bin/env python3
"""Self-test: prove the QA gates FAIL on known regressions (uses temporary copies; site/ untouched).

  1. guard patterns flag synthetic secrets and forbidden file names
  2. a mutated site copy (Guanacaste rewrite removed, EN hreflang removed, form field renamed,
     canonical changed, a page deleted) must fail check_routes.py and seo_i18n_check.py
  3. preview verification must fail on an untransformed copy (analytics/forms still active)
  4. (--browser) a copy with a broken image and a 2000px-wide element must fail browser_check.js

Usage: python3 -I tools/qa/selftest.py [--browser]
"""
import importlib.util, re, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
results = []


def ok(cond, label):
    results.append((bool(cond), label)); print(('PASS ' if cond else 'FAIL ') + label)


def free_port():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); p = s.getsockname()[1]; s.close(); return p


def serve(root):
    port = free_port()
    proc = subprocess.Popen([sys.executable, '-I', str(REPO / 'tools/baseline/netlify_like_server.py'), str(root), str(port)])
    time.sleep(1.0)
    return proc, f'http://127.0.0.1:{port}'


def run(cmd):
    r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


# 1. guard patterns
spec = importlib.util.spec_from_file_location('guard', REPO / 'tools/qa/guard_check.py')
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
fake = {
    'jwt': 'eyJ' + 'a' * 20 + '.eyJ' + 'b' * 20 + '.' + 'c' * 12,
    'github_token': 'ghp_' + 'A' * 36,
    'private_key': '-----BEGIN ' + 'PRIVATE KEY-----',
    'supabase_service_assignment': 'SUPABASE_SERVICE_ROLE_KEY=' + 'x' * 30,
}
for name, sample in fake.items():
    hits = []; g.scan_text(f'const x = "{sample}";', 'synthetic', hits)
    ok(any(h.startswith(name) for h in hits), f'guard flags synthetic {name}')
for bad in ['.env', 'config/.env.local', 'backup/crm-export.csv', 'leads.json', 'dump.sql', 'site/readme-claude-revision.md',
            'docs/SECURITY_REMEDIATION_PLAN.md', 'keys/id_rsa', 'archive.zip', 'command-center/state.json']:
    ok(any(re.search(rx, bad) for rx, _ in g.FORBIDDEN), f'guard forbids {bad}')
for good in ['site/index.html', 'tools/qa/browser_check.js', 'site/assets/projects/proyecto-01.webp']:
    ok(not any(re.search(rx, good) for rx, _ in g.FORBIDDEN), f'guard allows {good}')

with tempfile.TemporaryDirectory() as td:
    # 2. mutated site
    mut = Path(td) / 'site'; shutil.copytree(REPO / 'site', mut)
    # reproduce the pre-2026-11-19 Guanacaste routing (redirect stub + 301 instead of forced 200 rewrites)
    rd = (mut / '_redirects').read_text()
    (mut / '_redirects').write_text('/guanacaste-inversion-boutique /guanacaste-inversion-boutique/ 301\n' +
        '\n'.join(l for l in rd.splitlines() if 'guanacaste-inversion-boutique.html' not in l) + '\n')
    (mut / 'guanacaste-inversion-boutique.html').write_text('<!doctype html><meta http-equiv="refresh" content="0; url=/guanacaste-inversion-boutique/">')
    en = (mut / 'en/index.html').read_text(); (mut / 'en/index.html').write_text(re.sub(r'<link[^>]*hreflang="ru"[^>]*>', '', en, count=1))
    co = (mut / 'contacto.html').read_text(); (mut / 'contacto.html').write_text(co.replace('name="project-type"', 'name="project_type"'))
    lb = (mut / 'limon-inversion-boutique/index.html'); lb.write_text(lb.read_text().replace('limon-inversion-boutique/"', 'limon/"', 1))
    (mut / 'ru/presupuesto.html').unlink()
    proc, base = serve(mut)
    try:
        rc, out = run([sys.executable, '-I', 'tools/baseline/check_routes.py', base])
        ok(rc == 1 and 'guanacaste' in out.lower(), 'check_routes fails when the Guanacaste rewrite is removed')
        ok('form fields' in out, 'check_routes fails when a form field is renamed')
        ok('/ru/presupuesto: expected 200' in out, 'check_routes fails when a page is deleted')
        rc, out = run([sys.executable, '-I', 'tools/qa/seo_i18n_check.py', base])
        ok(rc == 1 and 'hreflang' in out, 'seo check fails when an hreflang link is removed')
        ok('/limon-inversion-boutique/: canonical' in out or 'canonical' in out, 'seo check fails when a canonical changes')
        if '--browser' in sys.argv:
            proc.terminate()
            idx = (mut / 'index.html').read_text()
            (mut / 'index.html').write_text(idx.replace('</body>', '<img src="assets/does-not-exist.webp" alt="x"><div style="width:2000px;height:10px"></div></body>', 1))
            proc, base = serve(mut)
            rc, out = run(['node', 'tools/qa/browser_check.js', base, '--out', str(Path(td) / 'qa')])
            ok(rc == 1 and 'does-not-exist.webp' in out, 'browser check fails on a missing asset')
            ok('page-level horizontal scroll' in out, 'browser check fails on new horizontal overflow')
    finally:
        proc.terminate()
    # 3. preview verify on raw copy
    raw = Path(td) / 'raw'; shutil.copytree(REPO / 'site', raw)
    rc, out = run([sys.executable, '-I', 'tools/preview/build_preview.py', '--verify', str(raw)])
    ok(rc == 1 and 'Google tag loader present' in out and 'Netlify Forms attribute present' in out,
       'preview verification fails when analytics/forms are still active')

failed = [l for c, l in results if not c]
print(f'\nselftest: {len(results) - len(failed)}/{len(results)} passed')
sys.exit(1 if failed else 0)
