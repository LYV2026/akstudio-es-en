#!/usr/bin/env python3
"""Review a CI artifact directory BEFORE upload. Treat every artifact and log as public.

Allowed: QA reports (.json/.txt/.md) and ONLY the approved screenshots listed in
tools/qa/baselines/approved_screenshots.json (public pages rendered from the local copy of the public
site by browser_check.js). Image content cannot be inspected automatically, so any other PNG, and any
report embedding images (data:image), is refused. Refused: any other file type, files outside the directory (symlinks),
oversized files, credential patterns, private-key markers, CRM/lead/prospect data markers,
private security tracker references, environment dumps and e-mail addresses other than the
public site's own. Exit 1 if anything is refused; nothing is printed from matched content.

Usage: python3 -I tools/qa/artifact_guard.py qa-out/public
"""
import importlib.util, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('guard', REPO / 'tools/qa/guard_check.py')
guard = importlib.util.module_from_spec(spec); spec.loader.exec_module(guard)

ALLOWED = {'.json', '.txt', '.md', '.png'}
NAME = re.compile(r'^[A-Za-z0-9_.\-/]+$')
MAX_FILE, MAX_TOTAL = 15_000_000, 120_000_000
PRIVATE = {
    'security tracker reference': r'\bSEC-\d{2}\b',
    'CRM / lead record': r'(?i)\b(crm|prospect|lead)[_ -]?(id|record|export|status)\b',
    'environment dump': r'(?m)^(?:[A-Z][A-Z0-9_]{2,}=\S+\n){3,}',
    'service-role reference': r'(?i)service[_-]?role',
    'local private path': r'/home/claude/|/mnt/user-data/',
    'embedded image (unreviewed screenshot)': r'data:image/',
}
PUBLIC_EMAIL_DOMAINS = ('akstudio.es', 'example.invalid', 'example.com')
APPROVED_PNG = set(__import__('json').loads((REPO / 'tools/qa/baselines/approved_screenshots.json').read_text())['approved'])


def review(root: Path):
    fails, total, n = [], 0, 0
    root = root.resolve()
    for fp in sorted(root.rglob('*')):
        rel = fp.relative_to(root).as_posix()
        if fp.is_symlink():
            fails.append(f'{rel}: symlink'); continue
        if not fp.is_file():
            continue
        n += 1; size = fp.stat().st_size; total += size
        if fp.suffix.lower() not in ALLOWED: fails.append(f'{rel}: file type not allowed')
        if not NAME.match(rel): fails.append(f'{rel}: unexpected characters in file name')
        if size > MAX_FILE: fails.append(f'{rel}: {size} bytes exceeds {MAX_FILE}')
        if fp.suffix.lower() == '.png':
            if rel not in APPROVED_PNG: fails.append(f'{rel}: screenshot not in the approved public list')
            if fp.read_bytes()[:8] != b'\x89PNG\r\n\x1a\n': fails.append(f'{rel}: not a PNG')
            continue
        text = fp.read_text(encoding='utf-8', errors='replace')
        hits = []; guard.scan_text(text, rel, hits)
        fails += [f'credential pattern: {h}' for h in hits]
        for why, rx in PRIVATE.items():
            if re.search(rx, text): fails.append(f'{rel}: {why}')
        for m in re.finditer(r'[A-Za-z0-9._%+-]+@([A-Za-z0-9.-]+\.[A-Za-z]{2,})', text):
            if not m.group(1).lower().endswith(PUBLIC_EMAIL_DOMAINS) and not re.match(r'\d', m.group(0)):
                fails.append(f'{rel}: e-mail address (domain {m.group(1)})'); break
    if total > MAX_TOTAL: fails.append(f'total {total} bytes exceeds {MAX_TOTAL}')
    return n, total, fails


if __name__ == '__main__':
    d = Path(sys.argv[1] if len(sys.argv) > 1 else 'qa-out/public')
    if not d.is_dir():
        print(f'artifact guard: {d} missing'); sys.exit(1)
    n, total, fails = review(d)
    print(f'artifact guard: {n} files, {total} bytes, {len(fails)} refused')
    for f in fails[:50]: print('  FAIL', f)
    sys.exit(1 if fails else 0)
