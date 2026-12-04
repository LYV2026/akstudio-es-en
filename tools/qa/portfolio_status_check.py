#!/usr/bin/env python3
"""Portfolio status integrity: every portfolio item on every page must match docs/content/PORTFOLIO_STATUS.json,
use a known status, and carry the matching caption label. 'built' (Obra construida) is only allowed when the
register records owner_confirmed: true and evidence. Usage: python3 -I tools/qa/portfolio_status_check.py [--site site] [--register FILE]"""
import json, re, sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def main(argv):
    site = Path(argv[argv.index('--site') + 1]) if '--site' in argv else REPO / 'site'
    reg = json.loads(Path(argv[argv.index('--register') + 1] if '--register' in argv else REPO / 'docs/content/PORTFOLIO_STATUS.json').read_text())
    labels, projects = reg['statuses'], {p['id']: p for p in reg['projects']}
    fails, n = [], 0
    for p in projects.values():
        if p['status'] not in labels: fails.append(f'register {p["id"]}: unknown status {p["status"]}')
        if p['status'] == 'built' and not (p.get('owner_confirmed') is True and str(p.get('evidence', '')).strip()):
            fails.append(f'register {p["id"]}: built status without owner confirmation and evidence')
    for fp in sorted(site.rglob('*.html')):
        html = fp.read_text(encoding='utf-8', errors='replace')
        for m in re.finditer(r'<figure[^>]*data-project="([^"]+)"[^>]*data-status="([^"]+)"[^>]*>(.*?)</figure>', html, re.S):
            n += 1; pid, st, body = m.groups(); where = f'{fp.relative_to(site)}:{pid}'
            p = projects.get(pid)
            if not p: fails.append(f'{where}: not in the register'); continue
            if st != p['status']: fails.append(f'{where}: page says {st}, register says {p["status"]}')
            cap = re.search(r'<figcaption><span>([^<·]+)', body)
            if not cap or cap.group(1).strip() != labels.get(st, '?'): fails.append(f'{where}: caption label does not match status "{labels.get(st)}"')
    print(f'portfolio: {n} items on pages, {len(projects)} in register, {sum(p["status"] == "built" for p in projects.values())} built; {len(fails)} problems')
    for f in fails: print('  FAIL', f)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
