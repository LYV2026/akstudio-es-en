#!/usr/bin/env python3
"""Self-test: prove every QA gate FAILS on the regression it exists to catch (temporary copies only;
site/ and the repository are never modified).

Usage: python3 -I tools/qa/selftest.py [--browser]
"""
import importlib.util, json, re, shutil, socket, subprocess, sys, tempfile, time
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PY = [sys.executable, '-I']
results = []


def ok(cond, label):
    results.append((bool(cond), label)); print(('PASS ' if cond else 'FAIL ') + label, flush=True)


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


def run(cmd, cwd=REPO):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, REPO / rel)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m


g = load('guard', 'tools/qa/guard_check.py')
TOKEN = 'ghp_' + 'Q7w' * 12  # synthetic, assembled at runtime

# ---------------------------------------------------------------- 1. secret patterns, no value printing
fake = {'jwt': 'eyJ' + 'a' * 20 + '.eyJ' + 'b' * 20 + '.' + 'c' * 12, 'github_token': TOKEN,
        'private_key': '-----BEGIN ' + 'PRIVATE KEY-----', 'supabase_service_assignment': 'SUPABASE_SERVICE_ROLE_KEY=' + 'x' * 30}
for name, sample in fake.items():
    hits = []; g.scan_text(f'const x = "{sample}";', 'synthetic', hits)
    ok(any(h.startswith(name) for h in hits), f'guard flags synthetic {name}')
    ok(not any(sample[3:12] in h for h in hits), f'guard output for {name} contains no part of the value')
for bad in ['.env', 'config/.env.local', 'backup/crm-export.csv', 'leads.json', 'dump.sql', 'site/readme-claude-revision.md',
            'docs/SECURITY_REMEDIATION_PLAN.md', 'keys/id_rsa', 'archive.zip', 'command-center/state.json']:
    ok(g.forbidden_reasons(bad), f'guard forbids {bad}')
for good in ['site/index.html', 'tools/qa/browser_check.js', 'site/assets/projects/proyecto-01.webp']:
    ok(not g.forbidden_reasons(good), f'guard allows {good}')

# ---------------------------------------------------------------- 2. CI policy + lockfiles
wf = (REPO / '.github/workflows/qa.yml').read_text()
ok(g.check_workflow(wf, 'qa.yml') == [], 'CI policy: current qa.yml is compliant')
mutations = {
    'write permission': wf.replace('contents: read', 'contents: write', 1),
    'unpinned action': wf.replace('actions/checkout@d23441a48e516b6c34aea4fa41551a30e30af803', 'actions/checkout@v6', 1),
    'npm install': wf.replace('npm ci --ignore-scripts --no-fund --no-audit\n', 'npm install\n', 1),
    'npm ci with install scripts': wf.replace('npm ci --ignore-scripts', 'npm ci', 1),
    'persisted credentials': wf.replace('persist-credentials: false', 'persist-credentials: true', 1),
    'repository secrets': wf.replace("python-version: '3.12'", "python-version: '3.12'\n          token: ${{ secrets.GH_TOKEN }}", 1),
    'privileged trigger': wf.replace('  workflow_dispatch:', '  workflow_dispatch:\n  pull_request_target:', 1),
    'artifact outside qa-out/public': wf.replace('path: qa-out/public', 'path: qa-out', 1),
    'upload without review': wf.replace('artifact_guard.py', 'artifact_check.py'),
    'non-blocking Lighthouse audit': wf.replace('working-directory: tools/qa/lighthouse\n        run: |', 'working-directory: tools/qa/lighthouse\n        continue-on-error: true\n        run: |', 1),
    'audit error ignored': wf.replace('run: npm audit --audit-level=moderate', 'run: npm audit --audit-level=moderate || true', 1),
}
for label, text in mutations.items():
    ok(text != wf and g.check_workflow(text, 'x'), f'CI policy fails on {label}')
for d in g.TOOLING_PACKAGES:
    pkg, lock = json.loads((REPO / d / 'package.json').read_text()), json.loads((REPO / d / 'package-lock.json').read_text())
    ok(g.check_lock(pkg, lock, d) == [], f'lockfile {d} is consistent')
pkg, lock = json.loads((REPO / 'tools/qa/package.json').read_text()), json.loads((REPO / 'tools/qa/package-lock.json').read_text())
l2 = json.loads(json.dumps(lock)); l2['packages']['node_modules/axe-core'].pop('integrity')
ok(g.check_lock(pkg, l2), 'lockfile check fails on a package without integrity')
l3 = json.loads(json.dumps(lock)); l3['packages']['node_modules/axe-core']['resolved'] = 'https://evil.example/axe-core.tgz'
ok(g.check_lock(pkg, l3), 'lockfile check fails on a non-registry tarball')
p2 = json.loads(json.dumps(pkg)); p2['devDependencies']['playwright'] = '^1.63.0'
ok(g.check_lock(p2, lock), 'lockfile check fails on a non-exact dependency / package.json drift')

with tempfile.TemporaryDirectory() as td:
    td = Path(td)
    # ------------------------------------------------------------ 3. staged / push-range scans, evidence
    clone = td / 'clone'
    run(['git', 'clone', '-q', '--shared', str(REPO), str(clone)])
    for rel in ['tools/qa/baselines/evidence.sha256']:
        (clone / rel).parent.mkdir(parents=True, exist_ok=True); shutil.copy(REPO / rel, clone / rel)
    (clone / 'notes.js').write_text(f'const t = "{TOKEN}";\n'); (clone / '.env').write_text('A=1\n')
    run(['git', 'add', '-f', 'notes.js', '.env'], cwd=clone)
    rc, out = run(PY + [str(REPO / 'tools/qa/guard_check.py'), '--staged', '--repo', str(clone)])
    ok(rc == 1 and 'staged:notes.js' in out and 'forbidden file (environment file): .env' in out, 'pre-commit scan fails on a staged secret and a staged .env')
    ok(TOKEN[4:14] not in out, 'pre-commit scan output contains no part of the secret')
    run(['git', '-c', 'user.name=t', '-c', 'user.email=t@example.invalid', 'commit', '-qm', 't'], cwd=clone)
    rc, out = run(PY + [str(REPO / 'tools/qa/guard_check.py'), '--range', 'HEAD~1..HEAD', '--repo', str(clone)])
    ok(rc == 1 and 'push:notes.js' in out, 'pre-push range scan fails on a committed secret')
    ev = clone / 'tools/baseline/route_cases.json'; ev.write_text(ev.read_text().replace('"guanacaste"', '"guanacaste2"', 1))
    v = g.evidence_violations(clone)
    ok(any('changed since baseline' in x for x in v) and any('pinned checksum' in x for x in v), 'evidence check fails when a historical route case is edited')

    # ------------------------------------------------------------ 4. preview builder safety + verification
    for out_dir, label in [(REPO / 'site', 'site/'), (REPO / 'site/assets', 'a folder inside site/'), (REPO, 'the repository root'), (REPO.parent, 'a parent of the repository')]:
        rc, out = run(PY + ['tools/preview/build_preview.py', 'site', str(out_dir)])
        ok(rc != 0 and 'refusing' in out, f'preview builder refuses to write into {label}')
    keep = td / 'keep'; keep.mkdir(); (keep / 'important.txt').write_text('x')
    rc, out = run(PY + ['tools/preview/build_preview.py', 'site', str(keep)])
    ok(rc != 0 and (keep / 'important.txt').exists(), 'preview builder never deletes a non-preview folder')
    prev = td / 'preview'
    rc, out = run(PY + ['tools/preview/build_preview.py', 'site', str(prev)])
    ok(rc == 0, 'preview builder succeeds on a fresh folder')
    raw = td / 'raw'; shutil.copytree(REPO / 'site', raw)
    rc, out = run(PY + ['tools/preview/build_preview.py', '--verify', str(raw)])
    ok(rc == 1 and 'Google tag loader present' in out and 'Netlify Forms attribute present' in out, 'preview verification fails when analytics/forms are active')
    bad = td / 'badprev'; shutil.copytree(prev, bad)
    c = (bad / 'contacto.html').read_text()
    c = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', '', c).replace('id="ak-preview-guard"', 'id="x"').replace('action="#preview-form-disabled"', 'action="/gracias"')
    (bad / 'contacto.html').write_text(c)
    (bad / 'investment.js').write_text((bad / 'investment.js').read_text() + '\nfetch("https://example.supabase.co/rest/v1/leads")\n')
    rc, out = run(PY + ['tools/preview/build_preview.py', '--verify', str(bad)])
    ok(rc == 1 and 'Content-Security-Policy meta missing' in out, 'preview verification fails without the CSP')
    ok('runtime guard is not the first script' in out, 'preview verification fails without the runtime guard')
    ok('form action not disabled' in out, 'preview verification fails when a form action is restored')
    ok('production endpoint' in out, 'preview verification fails on a CRM/analytics endpoint in a script')

    # ------------------------------------------------------------ 5. publish directory
    arc = td / 'arc'; arc.mkdir()
    subprocess.run(f'git archive 10fe075 site | tar -x -C {arc}', shell=True, cwd=REPO, check=True)
    pub = arc / 'site'
    rc, out = run(PY + ['tools/release/verify_publish_dir.py', str(pub), '--baseline'])
    ok(rc == 0, 'publish check passes on the sanitized baseline')
    (pub / 'readme-claude-revision.md').write_text('x')
    rc, out = run(PY + ['tools/release/verify_publish_dir.py', str(pub)])
    ok(rc == 1 and 'excluded internal note' in out, 'publish check refuses the excluded internal note')
    nest = td / 'nest'; (nest / 'site').mkdir(parents=True); shutil.copytree(REPO / 'site', nest / 'site', dirs_exist_ok=True)
    rc, out = run(PY + ['tools/release/verify_publish_dir.py', str(nest)])
    ok(rc == 1 and 'wrong publish directory' in out, 'publish check refuses the wrong publish directory')
    rc, out = run(PY + ['tools/release/verify_publish_dir.py', str(prev)])
    ok(rc == 1 and 'PREVIEW build' in out, 'publish check refuses a preview build')

    # ------------------------------------------------------------ 6. artifacts
    art = td / 'art'; art.mkdir()
    (art / 'report.json').write_text('{"ok": true}'); (art / 'screenshots').mkdir()
    (art / 'screenshots/mobile_contacto.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 20)
    rc, out = run(PY + ['tools/qa/artifact_guard.py', str(art)])
    ok(rc == 0, 'artifact guard passes clean reports and screenshots')
    tracker = 'SEC' + '-23'
    (art / 'leak.json').write_text(f'{{"t": "{TOKEN}", "n": "{tracker}", "who": "someone@gmail.com"}}'); (art / 'site.zip').write_bytes(b'PK')
    rc, out = run(PY + ['tools/qa/artifact_guard.py', str(art)])
    ok(rc == 1 and 'credential pattern' in out and 'security tracker' in out and 'e-mail' in out and 'file type not allowed' in out,
       'artifact guard refuses credentials, private references, e-mails and archives')
    ok(TOKEN[4:14] not in out, 'artifact guard output contains no part of the secret')
    art2 = td / 'art2'; (art2 / 'screenshots').mkdir(parents=True)
    (art2 / 'screenshots/admin-panel.png').write_bytes(b'\x89PNG\r\n\x1a\n' + b'0' * 20)
    (art2 / 'lh.json').write_text('{"final-screenshot": "data:image/jpeg;base64,AAAA"}')
    rc, out = run(PY + ['tools/qa/artifact_guard.py', str(art2)])
    ok(rc == 1 and 'not in the approved public list' in out and 'embedded image' in out, 'artifact guard refuses unapproved screenshots and embedded images')

    # ------------------------------------------------------------ 7. mutated site: routes, SEO, links, content, discovery
    mut = td / 'site'; shutil.copytree(REPO / 'site', mut)
    rd = (mut / '_redirects').read_text()
    (mut / '_redirects').write_text('/guanacaste-inversion-boutique /guanacaste-inversion-boutique/ 301\n' +
        '\n'.join(l for l in rd.splitlines() if 'guanacaste-inversion-boutique.html' not in l) + '\n/old-page /does-not-exist 301\n')
    (mut / 'guanacaste-inversion-boutique.html').write_text('<!doctype html><meta http-equiv="refresh" content="0; url=/guanacaste-inversion-boutique/">')
    en = (mut / 'en/index.html').read_text(); (mut / 'en/index.html').write_text(re.sub(r'<link[^>]*hreflang="ru"[^>]*>', '', en, count=1))
    co = (mut / 'contacto.html').read_text(); (mut / 'contacto.html').write_text(co.replace('name="project-type"', 'name="project_type"'))
    lb = mut / 'limon-inversion-boutique/index.html'; lb.write_text(lb.read_text().replace('limon-inversion-boutique/"', 'limon/"', 1))
    (mut / 'ru/presupuesto.html').unlink()
    inv = json.loads((REPO / 'tools/qa/baselines/content_inventory.json').read_text())
    victim = sorted(m for m in inv['media'] if m.endswith('.webp'))[0]
    (mut / victim).unlink()
    idx = (mut / 'index.html').read_text()
    idx = idx.replace('https://akstudioroi.netlify.app', 'https://example.invalid').replace('</body>', '<a href="/contacto#no-such-anchor">x</a></body>', 1)
    (mut / 'index.html').write_text(idx)
    for fp in mut.rglob('*.html'):
        t = fp.read_text()
        if 'akstudioroi.netlify.app' in t: fp.write_text(t.replace('https://akstudioroi.netlify.app', 'https://example.invalid'))
    (mut / 'nueva-pagina.html').write_text('<!doctype html><html lang="es"><head><title>Nueva</title></head><body><main><h1>Nueva</h1><img src="assets/hero-bg.jpg"></main></body></html>')
    proc, base = serve(mut)
    try:
        rc, out = run(PY + ['tools/baseline/check_routes.py', base])
        ok(rc == 1 and 'guanacaste' in out.lower(), 'routes: fail when the Guanacaste rewrite is removed')
        ok('form fields' in out, 'routes: fail when a form field is renamed')
        ok('/ru/presupuesto: expected 200' in out, 'routes: fail when a page is deleted')
        rc, out = run(PY + ['tools/qa/seo_i18n_check.py', base, '--site', str(mut)])
        ok(rc == 1 and 'hreflang' in out, 'SEO: fail when an hreflang link is removed')
        ok('canonical' in out, 'SEO: fail when a canonical changes')
        ok('new route' in out and '/nueva-pagina' in out and 'missing-canonical:/nueva-pagina' in out, 'SEO: a new page is discovered and must meet the invariants')
        rc, out = run(PY + ['tools/qa/links_check.py', base, '--site', str(mut)])
        ok(rc == 1 and 'anchor:/->/contacto#no-such-anchor' in out, 'links: fail on a broken anchor')
        ok('redirect-destination:/old-page->/does-not-exist' in out, 'links: fail on a redirect to a missing destination')
        rc, out = run(PY + ['tools/qa/content_inventory.py', '--site', str(mut)])
        ok(rc == 1 and f'file:{victim}: file deleted' in out and f'media:{victim}' in out, 'content: fail when an image is deleted')
        ok('tool:https://akstudioroi.netlify.app' in out, 'content: fail when a tool link disappears')
        ok('page:/ru/presupuesto: page removed' in out and 'form:/contacto:akstudio-contact' in out, 'content: fail on a removed page and a changed form')
        reg = td / 'register.json'
        reg.write_text(json.dumps({'entries': [{'item': 'tool:https://akstudioroi.netlify.app', 'action': 'replace', 'replacement': 'new tool page',
                                                 'reason': 'selftest', 'approved_by': 'selftest', 'date': '2026-12-01'},
                                                {'item': f'file:{victim}', 'action': 'remove', 'reason': 'no approver'}]}))
        rc, out = run(PY + ['tools/qa/content_inventory.py', '--site', str(mut), '--register', str(reg)])
        ok('approved tool:https://akstudioroi.netlify.app' in out and 'missing approved_by' in out, 'content: approved register entries pass, incomplete ones fail')
        if '--browser' in sys.argv:
            rc, out = run(['node', 'tools/qa/browser_check.js', base, '--site', str(mut), '--out', str(td / 'qa')])
            ok(rc == 1 and '/nueva-pagina' in out and 'a11y (new page) /nueva-pagina' in out and 'img_missing_alt' in out, 'browser: a new page is covered with strict accessibility rules')
            ok(victim.rsplit('/', 1)[-1] in out, 'browser: fail on a missing asset')
            proc.terminate()
            (mut / 'index.html').write_text(idx.replace('</body>', '<div style="width:2000px;height:10px"></div></body>', 1))
            proc, base = serve(mut)
            rc, out = run(['node', 'tools/qa/browser_check.js', base, '--site', str(mut), '--out', str(td / 'qa')])
            ok('page-level horizontal scroll' in out, 'browser: fail on new horizontal overflow')
    finally:
        proc.terminate()

    # ------------------------------------------------------------ portfolio status
    reg = json.loads((REPO / 'docs/content/PORTFOLIO_STATUS.json').read_text())
    reg['projects'][0]['status'] = 'built'; rp = td / 'pf.json'; rp.write_text(json.dumps(reg))
    rc, out = run(PY + ['tools/qa/portfolio_status_check.py', '--register', str(rp)])
    ok(rc == 1 and 'without owner confirmation' in out and 'register says built' in out, 'portfolio: built status without owner confirmation fails')

    # ------------------------------------------------------------ 8. mode report
    rc, out = run(PY + ['tools/qa/run_gates.py', '--site', str(mut), '--out', str(td / 'mode'), '--preview-out', str(td / 'mprev'), '--no-browser'])
    rep = (td / 'mode/MODE_REPORT.md').read_text() if (td / 'mode/MODE_REPORT.md').exists() else ''
    ok(rc == 1 and 'Mode: **redesign**' in rep and re.search(r'\| routes-fingerprints \|.*\| not applicable in this mode \|', rep)
       and re.search(r'\| routes-behaviour \|.*\| FAIL', rep), 'mode report: redesign mode skips fingerprints and still fails behaviour/content gates')

    # ------------------------------------------------------------ 9. browser runtime isolation
    rc, out = run(['node', '-e', "const {sameOrigin:s}=require('./tools/qa/lib/origin');process.exit(s('http://127.0.0.1:8899/a','http://127.0.0.1:8899')&&!s('http://127.0.0.1:88990/a','http://127.0.0.1:8899')&&!s('http://127.0.0.1:8899.evil.example/','http://127.0.0.1:8899')?0:1)"])
    ok(rc == 0, 'origin check is exact (no prefix matches)')
    for f in ['tools/qa/browser_check.js', 'tools/qa/preview_isolation_test.js']:
        t = (REPO / f).read_text()
        ok("serviceWorkers: 'block'" in t and 'startsWith(BASE' not in t, f'{f}: service workers blocked, no prefix origin checks')
    if '--browser' in sys.argv:
        proc, base = serve(raw)
        try:
            rc, out = run(['node', 'tools/qa/preview_isolation_test.js', base, '--site', str(raw), '--out', str(td / 'iso')])
            ok(rc == 1 and 'POST request issued' in out and 'production endpoint requested' in out, 'isolation test fails on an unprotected build (form POST, analytics)')
        finally:
            proc.terminate()
        proc, base = serve(prev)
        try:
            rc, out = run(['node', 'tools/qa/preview_isolation_test.js', base, '--site', str(prev), '--out', str(td / 'iso2')])
            ok(rc == 0 and '0 failures' in out, 'isolation test passes on the preview build')
        finally:
            proc.terminate()

failed = [l for c, l in results if not c]
print(f'\nselftest: {len(results) - len(failed)}/{len(results)} passed')
sys.exit(1 if failed else 0)
