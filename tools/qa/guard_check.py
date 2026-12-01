#!/usr/bin/env python3
"""Repository guards (no network, read-only):

  secrets    : credential patterns in the working tree and (with --history) in every committed blob
  forbidden  : sensitive file types/names that must never be in this public repository
               (env files, keys, database dumps, spreadsheets/CSV exports, archives, backups,
               security plans, CRM data, the excluded internal note)
  third-party: external script/style/iframe origins used by site/ must match the reviewed
               allowlist in tools/qa/baselines/third_party_baseline.json (a new third-party
               dependency fails until it is reviewed and added on purpose)
  drift      : reports which site/ files differ from the verified production baseline manifest
               (informational: intentional redesign work will drift)

Usage: python3 -I tools/qa/guard_check.py [--history] [--update-third-party]
Exit 1 on any secret, forbidden file or unreviewed third-party origin.
"""
import hashlib, json, re, subprocess, sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

REPO = Path(__file__).resolve().parents[2]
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


def git(*args):
    return subprocess.run(['git', *args], cwd=REPO, capture_output=True, text=True, check=True).stdout


def tracked_and_new():
    out = git('ls-files', '-z', '--cached', '--others', '--exclude-standard')
    return [p for p in out.split('\0') if p]


def scan_text(text, where, hits):
    for name, rx in SECRET_PATTERNS.items():
        for m in re.finditer(rx, text):
            hits.append(f'{name} in {where}: {m.group(0)[:10]}…')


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


def main():
    history = '--history' in sys.argv
    files = tracked_and_new()
    fails = []

    # forbidden files
    for p in files:
        if p in ALLOW_PATHS:
            continue
        for rx, why in FORBIDDEN:
            if re.search(rx, p):
                fails.append(f'forbidden file ({why}): {p}')

    # secrets — working tree
    hits = []
    for p in files:
        if p in SKIP_SECRET_SCAN:
            continue
        fp = REPO / p
        if not fp.is_file() or fp.stat().st_size > 5_000_000:
            continue
        try:
            scan_text(fp.read_text(encoding='utf-8'), p, hits)
        except UnicodeDecodeError:
            continue  # binary
    # secrets — full history (every blob ever committed)
    if history:
        seen = set()
        for line in git('rev-list', '--objects', '--all').splitlines():
            parts = line.split(' ', 1)
            if len(parts) != 2 or parts[1] in SKIP_SECRET_SCAN:
                continue
            sha, p = parts
            if sha in seen:
                continue
            seen.add(sha)
            if subprocess.run(['git', 'cat-file', '-t', sha], cwd=REPO, capture_output=True, text=True).stdout.strip() != 'blob':
                continue
            size = int(subprocess.run(['git', 'cat-file', '-s', sha], cwd=REPO, capture_output=True, text=True).stdout)
            if size > 5_000_000:
                continue
            data = subprocess.run(['git', 'cat-file', 'blob', sha], cwd=REPO, capture_output=True).stdout
            try:
                scan_text(data.decode('utf-8'), f'history:{p}@{sha[:7]}', hits)
            except UnicodeDecodeError:
                pass
    fails += [f'secret pattern: {h}' for h in hits]

    # third-party origins in site/
    origins = {}
    for fp in sorted((REPO / 'site').rglob('*.html')):
        e = Ext(); e.feed(fp.read_text(encoding='utf-8', errors='replace'))
        for o in e.origins:
            origins.setdefault(o, []).append(fp.relative_to(REPO / 'site').as_posix())
    tp_file = REPO / 'tools/qa/baselines/third_party_baseline.json'
    if '--update-third-party' in sys.argv:
        tp_file.write_text(json.dumps({o: len(v) for o, v in sorted(origins.items())}, indent=1) + '\n')
        print(f'third-party baseline written: {len(origins)} origins')
    allowed = set(json.loads(tp_file.read_text()))
    for o in sorted(set(origins) - allowed):
        fails.append(f'unreviewed third-party origin {o} (in {", ".join(origins[o][:3])})')

    # drift vs verified production baseline
    drift = []
    for line in (REPO / 'baseline/MANIFEST.sha256').read_text().splitlines():
        h, p = line.split('  ', 1)
        fp = REPO / 'site' / p
        if not fp.exists():
            drift.append(f'missing {p}')
        elif hashlib.sha256(fp.read_bytes()).hexdigest() != h:
            drift.append(f'changed {p}')
    listed = {l.split('  ', 1)[1] for l in (REPO / 'baseline/MANIFEST.sha256').read_text().splitlines()}
    drift += [f'added {p.relative_to(REPO / "site").as_posix()}' for p in (REPO / 'site').rglob('*') if p.is_file() and p.relative_to(REPO / 'site').as_posix() not in listed]

    print(f'guards: {len(files)} files, history scan {"on" if history else "off"}, '
          f'{len(hits)} secret hits, {sum(1 for f in fails if f.startswith("forbidden"))} forbidden files, '
          f'{len(origins)} third-party origins ({len(set(origins) - allowed)} unreviewed), baseline drift {len(drift)} files')
    for f in fails: print('  FAIL', f)
    for d in drift[:40]: print('  drift', d)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
