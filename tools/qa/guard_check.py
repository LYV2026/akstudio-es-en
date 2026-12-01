#!/usr/bin/env python3
"""Repository guards (no network, read-only). Findings never print secret values or fragments:
only the rule name, location and match length.

  secrets     : credential patterns in the working tree; --history scans every committed blob;
                --staged scans the index (pre-commit); --range A..B scans blobs about to be pushed
  forbidden   : sensitive file types/names that must never be in this public repository
  third-party : external script/style/iframe origins in site/ must match the reviewed allowlist
  evidence    : the original production evidence (manifests, live reference, the 196 historical
                route cases) must be byte-identical to baseline commit 10fe075
  ci-policy   : workflows stay read-only (contents: read), every action pinned to a commit SHA,
                no persisted credentials, no secrets, no pull_request_target, npm ci only,
                artifacts uploaded only from qa-out/public after artifact_guard.py
  lockfiles   : every tooling package.json has a lockfile v3 whose root deps match and whose
                packages all resolve from registry.npmjs.org with sha512 integrity
  drift       : which site/ files differ from the production manifest (informational)

Usage: python3 -I tools/qa/guard_check.py [--history] [--staged] [--range A..B] [--repo DIR]
                                          [--update-third-party]
Exit 1 on any secret, forbidden file, unreviewed third-party origin, evidence change, CI-policy
or lockfile violation.
"""
import hashlib, json, re, subprocess, sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

HERE_REPO = Path(__file__).resolve().parents[2]
BASELINE_COMMIT = '10fe075f82fdd8584e0f3757b26c9102b9567240'
SECRET_PATTERNS = {
    'jwt': r'eyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{10,}',
    'openai_or_anthropic_key': r'\bsk-(?:ant-)?[A-Za-z0-9_-]{20,}',
    'google_api_key': r'\bAIza[0-9A-Za-z_-]{35}\b',
    'github_token': r'\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b|\bgithub_pat_[A-Za-z0-9_]{40,}',
    'aws_access_key': r'\bAKIA[0-9A-Z]{16}\b',
    'private_key': r'-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----',
    'slack_token': r'\bxox[abprs]-[A-Za-z0-9-]{10,}',
    'stripe_live': r'\b(?:sk|rk)_live_[A-Za-z0-9]{16,}',
    'supabase_service_assignment': r'(?i)supabase[_-]?service[_-]?(?:role[_-]?)?key\s*[:=]\s*["\']?[A-Za-z0-9._-]{20,}',
    'generic_secret_assignment': r'(?i)\b(?:api[_-]?secret|client[_-]?secret|secret[_-]?key|access[_-]?token|password)\s*[:=]\s*["\'][^"\'\s]{8,}["\']',
    'web3forms_key': r'(?i)access_key["\']?\s*[:=]\s*["\'][0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}["\']',
    'url_with_credentials': r'\b[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s:@]{6,}@[^/\s]+',
}
FORBIDDEN = [
    (r'(^|/)\.env(\.|$)', 'environment file'),
    (r'\.(pem|key|p12|pfx|jks|keystore|ppk)$', 'key material'),
    (r'\.(sql|dump|sqlite3?|db|bak|backup)$', 'database dump / backup'),
    (r'\.(csv|tsv|xlsx?|xlsm|ods|numbers)$', 'spreadsheet / data export (CRM risk)'),
    (r'\.(zip|tar|tgz|gz|7z|rar|age|gpg)$', 'archive / encrypted bundle'),
    (r'(^|/)id_(rsa|ed25519|ecdsa)(\.pub)?$', 'ssh key'),
    (r'(?i)security[_-]?(remediation|review|and[_-]?data)', 'private security documentation'),
    (r'(?i)(^|/)[^/]*(crm|prospect|leads?)[^/]*\.(json|md|txt)$', 'CRM / lead data'),
    (r'(?i)command[_-]?center', 'internal Command Center data'),
    (r'(^|/)readme-claude-revision\.md$', 'excluded internal note (owner decision 2026-11-29)'),
    (r'(?i)(^|/)credentials?(\.|/|$)', 'credentials file'),
]
ALLOW_PATHS = {'tools/baseline/live_reference.tsv'}  # public fingerprints of the live site (tsv by design)
SKIP_SECRET_SCAN = {'tools/qa/guard_check.py'}        # contains the patterns themselves
EVIDENCE = ['baseline/MANIFEST.sha256', 'baseline/MANIFEST.original-archive.sha256',
            'tools/baseline/live_reference.tsv', 'tools/baseline/route_cases.json']
TOOLING_PACKAGES = ['tools/qa', 'tools/qa/lighthouse']
ARTIFACT_DIR = 'qa-out/public'


def git(repo, *args, binary=False):
    r = subprocess.run(['git', *args], cwd=repo, capture_output=True, text=not binary)
    if r.returncode:
        raise RuntimeError(f'git {args[0]} failed')
    return r.stdout


def scan_text(text, where, hits):
    """Append one finding per match: rule, location, line, length. Never the matched value."""
    for name, rx in SECRET_PATTERNS.items():
        for m in re.finditer(rx, text):
            line = text.count('\n', 0, m.start()) + 1
            hits.append(f'{name} in {where}:{line} (match length {len(m.group(0))}, value not shown)')


def forbidden_reasons(path):
    if path in ALLOW_PATHS:
        return []
    return [why for rx, why in FORBIDDEN if re.search(rx, path)]


def scan_blob(repo, sha, where, hits):
    if git(repo, 'cat-file', '-t', sha).strip() != 'blob':
        return
    if int(git(repo, 'cat-file', '-s', sha)) > 5_000_000:
        return
    try:
        scan_text(git(repo, 'cat-file', 'blob', sha, binary=True).decode('utf-8'), where, hits)
    except UnicodeDecodeError:
        pass


class Ext(HTMLParser):
    def __init__(self):
        super().__init__(); self.origins = set()

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        url = None
        if tag == 'script': url = a.get('src')
        elif tag == 'link' and (a.get('rel') or '').lower() in ('stylesheet', 'preload', 'modulepreload', 'preconnect', 'dns-prefetch'): url = a.get('href')
        elif tag in ('iframe', 'embed', 'object'): url = a.get('src') or a.get('data')
        if url and re.match(r'(?i)^(https?:)?//', url):
            u = urlsplit(url if not url.startswith('//') else 'https:' + url)
            self.origins.add(f'{tag}:{u.scheme}://{u.netloc}')


# ---------------------------------------------------------------- CI policy
def check_workflow(text, name='workflow'):
    """Line-based policy check (no YAML dependency). Returns a list of violations."""
    v = []
    if not re.search(r'(?m)^permissions:\s*\n\s+contents:\s*read\s*$', text):
        v.append(f'{name}: top-level permissions must be exactly "contents: read"')
    for m in re.finditer(r'(?m)^\s+([a-z-]+):\s*(write|write-all)\s*$', text):
        v.append(f'{name}: write permission "{m.group(1)}"')
    if re.search(r'(?m)^permissions:\s*write-all', text):
        v.append(f'{name}: permissions write-all')
    if re.search(r'pull_request_target|workflow_run', text):
        v.append(f'{name}: privileged trigger (pull_request_target / workflow_run)')
    if re.search(r'\$\{\{\s*secrets\.', text):
        v.append(f'{name}: uses repository secrets')
    for m in re.finditer(r'(?m)^\s*-?\s*uses:\s*(\S+)', text):
        ref = m.group(1)
        if ref.startswith('./'):
            continue
        if not re.fullmatch(r'[\w.-]+/[\w./-]+@[0-9a-f]{40}', ref):
            v.append(f'{name}: action not pinned to a commit SHA: {ref}')
    for block in re.split(r'(?m)^\s*- uses: ', text)[1:]:
        if block.startswith('actions/checkout@') and not re.search(r'persist-credentials:\s*false', block.split('\n      - ')[0]):
            v.append(f'{name}: actions/checkout without persist-credentials: false')
    for m in re.finditer(r'(?m)^(?!\s*#).*\bnpm (?:install|i)\b(?![^\n]*--package-lock-only)', text):
        v.append(f'{name}: "npm install" (use npm ci with a committed lockfile)')
    for m in re.finditer(r'(?m)^(?!\s*#).*\bnpm ci\b(?![^\n]*--ignore-scripts)', text):
        v.append(f'{name}: npm ci without --ignore-scripts')
    for block in re.split(r'(?m)^\s*(?:- )?uses: ', text)[1:]:
        if block.startswith('actions/upload-artifact@'):
            body = block.split('\n      - ')[0]
            paths = re.findall(r'(?m)^\s+path:\s*(\S+)', body)
            if paths != [ARTIFACT_DIR]:
                v.append(f'{name}: artifacts may only be uploaded from {ARTIFACT_DIR} (found {paths})')
    steps = re.split(r'\n      - ', text)
    for d in TOOLING_PACKAGES if 'npm ci' in text else []:
        if d not in text:
            continue
        audited = [st for st in steps if 'npm audit' in st and (f'working-directory: {d}\n' in st or f'cd {d} ' in st)
                   and 'continue-on-error: true' not in st and '|| ' not in st.split('npm audit', 1)[1].split('\n', 1)[0]]
        if not audited:
            v.append(f'{name}: no blocking "npm audit" step for {d}')
    if 'actions/upload-artifact@' in text and 'artifact_guard.py' not in text:
        v.append(f'{name}: artifact upload without tools/qa/artifact_guard.py review step')
    return v


def check_lock(pkg, lock, where='tools'):
    v = []
    if lock.get('lockfileVersion') != 3:
        v.append(f'{where}: lockfileVersion must be 3')
    root = (lock.get('packages') or {}).get('', {})
    for k in ('dependencies', 'devDependencies'):
        if (pkg.get(k) or {}) != (root.get(k) or {}):
            v.append(f'{where}: lockfile root {k} differ from package.json')
    for spec in list((pkg.get('devDependencies') or {}).values()) + list((pkg.get('dependencies') or {}).values()):
        if not re.fullmatch(r'\d+\.\d+\.\d+', spec):
            v.append(f'{where}: dependency spec "{spec}" is not an exact version')
    for path, meta in (lock.get('packages') or {}).items():
        if not path or meta.get('link'):
            continue
        if not str(meta.get('resolved', '')).startswith('https://registry.npmjs.org/'):
            v.append(f'{where}: {path} not resolved from registry.npmjs.org')
        if not str(meta.get('integrity', '')).startswith('sha512-'):
            v.append(f'{where}: {path} missing sha512 integrity')
    return v


def evidence_violations(repo):
    v = []
    pinned_file = repo / 'tools/qa/baselines/evidence.sha256'
    pinned = dict(reversed(l.split('  ', 1)) for l in pinned_file.read_text().splitlines()) if pinned_file.exists() else {}
    have_commit = subprocess.run(['git', 'cat-file', '-e', BASELINE_COMMIT], cwd=repo, capture_output=True).returncode == 0
    for p in EVIDENCE:
        fp = repo / p
        if not fp.exists():
            v.append(f'evidence missing: {p}'); continue
        cur = hashlib.sha256(fp.read_bytes()).hexdigest()
        if have_commit:
            ref = hashlib.sha256(git(repo, 'show', f'{BASELINE_COMMIT}:{p}', binary=True)).hexdigest()
            if cur != ref:
                v.append(f'evidence changed since baseline 10fe075: {p}')
        if pinned and pinned.get(p) != cur:
            v.append(f'evidence differs from pinned checksum: {p}')
    if not pinned:
        v.append('tools/qa/baselines/evidence.sha256 missing')
    return v


def main(argv):
    repo = Path(argv[argv.index('--repo') + 1]).resolve() if '--repo' in argv else HERE_REPO
    fails, hits = [], []

    # --- pre-commit: staged content only
    if '--staged' in argv:
        names = [p for p in git(repo, 'diff', '--cached', '--name-only', '--diff-filter=ACMR', '-z').split('\0') if p]
        for p in names:
            fails += [f'forbidden file ({w}): {p}' for w in forbidden_reasons(p)]
            if p in SKIP_SECRET_SCAN:
                continue
            sha = git(repo, 'rev-parse', f':{p}').strip()
            scan_blob(repo, sha, f'staged:{p}', hits)
        fails += [f'secret pattern: {h}' for h in hits]
        print(f'guards (staged): {len(names)} files, {len(hits)} secret hits, {sum(f.startswith("forbidden") for f in fails)} forbidden files')
        for f in fails: print('  FAIL', f)
        return 1 if fails else 0

    # --- pre-push: every blob introduced by the commits about to be pushed
    if '--range' in argv:
        rng = argv[argv.index('--range') + 1]
        seen = set(); n = 0
        for line in git(repo, 'rev-list', '--objects', *rng.split()).splitlines():
            parts = line.split(' ', 1)
            if len(parts) != 2 or parts[0] in seen:
                continue
            seen.add(parts[0]); n += 1
            fails += [f'forbidden file ({w}): {parts[1]}' for w in forbidden_reasons(parts[1])]
            if parts[1] not in SKIP_SECRET_SCAN:
                scan_blob(repo, parts[0], f'push:{parts[1]}@{parts[0][:7]}', hits)
        fails += [f'secret pattern: {h}' for h in hits]
        print(f'guards (push range {rng}): {n} objects, {len(hits)} secret hits, {sum(f.startswith("forbidden") for f in fails)} forbidden files')
        for f in fails: print('  FAIL', f)
        return 1 if fails else 0

    files = [p for p in git(repo, 'ls-files', '-z', '--cached', '--others', '--exclude-standard').split('\0') if p]
    for p in files:
        fails += [f'forbidden file ({w}): {p}' for w in forbidden_reasons(p)]
    for p in files:
        fp = repo / p
        if p in SKIP_SECRET_SCAN or not fp.is_file() or fp.stat().st_size > 5_000_000:
            continue
        try:
            scan_text(fp.read_text(encoding='utf-8'), p, hits)
        except UnicodeDecodeError:
            continue
    if '--history' in argv:
        seen = set()
        for line in git(repo, 'rev-list', '--objects', '--all').splitlines():
            parts = line.split(' ', 1)
            if len(parts) != 2 or parts[1] in SKIP_SECRET_SCAN or parts[0] in seen:
                continue
            seen.add(parts[0])
            scan_blob(repo, parts[0], f'history:{parts[1]}@{parts[0][:7]}', hits)
    fails += [f'secret pattern: {h}' for h in hits]

    # third-party origins in site/
    origins = {}
    for fp in sorted((repo / 'site').rglob('*.html')):
        e = Ext(); e.feed(fp.read_text(encoding='utf-8', errors='replace'))
        for o in e.origins:
            origins.setdefault(o, []).append(fp.relative_to(repo / 'site').as_posix())
    tp_file = repo / 'tools/qa/baselines/third_party_baseline.json'
    if '--update-third-party' in argv:
        tp_file.write_text(json.dumps({o: len(v) for o, v in sorted(origins.items())}, indent=1) + '\n')
        print(f'third-party baseline written: {len(origins)} origins')
    allowed = set(json.loads(tp_file.read_text()))
    for o in sorted(set(origins) - allowed):
        fails.append(f'unreviewed third-party origin {o} (in {", ".join(origins[o][:3])})')

    # immutable evidence
    ev = evidence_violations(repo); fails += ev

    # CI policy
    wf = sorted((repo / '.github/workflows').glob('*.y*ml'))
    pol = [x for f in wf for x in check_workflow(f.read_text(), f.name)]
    fails += pol

    # lockfiles
    lk = []
    for d in TOOLING_PACKAGES:
        pj, pl = repo / d / 'package.json', repo / d / 'package-lock.json'
        if not pj.exists():
            continue
        if not pl.exists():
            lk.append(f'{d}: package-lock.json missing'); continue
        lk += check_lock(json.loads(pj.read_text()), json.loads(pl.read_text()), d)
    fails += lk

    # drift vs verified production baseline (informational)
    drift = []
    manifest = (repo / 'baseline/MANIFEST.sha256').read_text().splitlines()
    for line in manifest:
        h, p = line.split('  ', 1)
        fp = repo / 'site' / p
        if not fp.exists():
            drift.append(f'missing {p}')
        elif hashlib.sha256(fp.read_bytes()).hexdigest() != h:
            drift.append(f'changed {p}')
    listed = {l.split('  ', 1)[1] for l in manifest}
    drift += [f'added {p.relative_to(repo / "site").as_posix()}' for p in (repo / 'site').rglob('*') if p.is_file() and p.relative_to(repo / 'site').as_posix() not in listed]

    print(f'guards: {len(files)} files, history scan {"on" if "--history" in argv else "off"}, '
          f'{len(hits)} secret hits, {sum(1 for f in fails if f.startswith("forbidden"))} forbidden files, '
          f'{len(origins)} third-party origins ({len(set(origins) - allowed)} unreviewed), '
          f'evidence {len(EVIDENCE) - len(ev)}/{len(EVIDENCE)} intact, {len(wf)} workflows ({len(pol)} policy violations), '
          f'lockfiles {len(lk)} violations, baseline drift {len(drift)} files')
    for f in fails: print('  FAIL', f)
    for d in drift[:40]: print('  drift', d)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
