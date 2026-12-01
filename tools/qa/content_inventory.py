#!/usr/bin/env python3
"""Content inventory + change register (static, no network). Protects CONTENT, not bytes, so it keeps
working after the redesign changes every file and byte fingerprints are no longer applicable.

Inventory (tools/qa/baselines/content_inventory.json), built from the site directory:
  page:<route>          every page and its language (title, H1, headings, word count: informational)
  file:<path>           every file shipped in the site (images, videos, scripts, styles, data)
  media:<path>          every image / video referenced by HTML, CSS or JS (src, srcset, poster, url())
  article:<route>       every article (JSON-LD Article or linked from a blog list)
  tool:<url>            every link to an AK Studio tool (tool subdomains, *.netlify.app, *.vercel.app)
  form:<route>:<name>   every form with its exact field names
  link:<url>            every other external link (informational only)

Check (default) FAILS when a baseline item disappears or changes in a protected way:
  page missing or language changed · file deleted · media no longer referenced anywhere · article
  missing or no longer linked from a blog list · tool link gone from the whole site · form missing or
  fields changed — UNLESS docs/content/CHANGE_REGISTER.json has an approved entry for that item.
New items are reported. Usage:
  python3 -I tools/qa/content_inventory.py [--site site] [--register FILE] [--update]
"""
import json, re, sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

sys.path.insert(0, __import__('os').path.dirname(__file__))
from discover_routes import file_route, lang_of  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
INV = REPO / 'tools/qa/baselines/content_inventory.json'
REGISTER = REPO / 'docs/content/CHANGE_REGISTER.json'
MEDIA = re.compile(r'\.(jpe?g|png|webp|avif|gif|svg|ico|mp4|webm|mov)$', re.I)
TOOL_HOST = re.compile(r'(^|\.)(netlify\.app|vercel\.app)$|^(hipotecario|catastro|calculadora|roi|landfinder|land|leads?)\.akstudio\.es$', re.I)
SITE_HOSTS = ('akstudio.es', 'www.akstudio.es')
REQUIRED_ENTRY_FIELDS = ('item', 'action', 'reason', 'approved_by', 'date')


class Parse(HTMLParser):
    def __init__(self):
        super().__init__(); self.d = {'lang': None, 'title': '', 'h1': '', 'headings': [], 'refs': set(), 'hrefs': [],
                                      'forms': [], 'article': False, 'words': 0}
        self._t = None; self._buf = ''; self._form = None; self._ld = False

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        if tag == 'html': self.d['lang'] = a.get('lang')
        if tag in ('title', 'h1', 'h2', 'h3'): self._t = tag; self._buf = ''
        for k in ('src', 'poster', 'data-src', 'href', 'content'):
            if a.get(k) and MEDIA.search(urlsplit(a[k]).path): self.d['refs'].add(a[k])
        for k in ('srcset', 'data-srcset'):
            for part in a.get(k, '').split(','):
                if part.strip(): self.d['refs'].add(part.strip().split()[0])
        if a.get('style'):
            self.d['refs'].update(re.findall(r'url\(["\']?([^"\')]+)', a['style']))
        if tag == 'a' and a.get('href'): self.d['hrefs'].append(a['href'].strip())
        if tag == 'form': self._form = {'name': a.get('name', ''), 'fields': []}; self.d['forms'].append(self._form)
        if tag in ('input', 'select', 'textarea', 'button') and self._form is not None and a.get('name'):
            self._form['fields'].append(a['name'])
        if tag == 'script' and a.get('type') == 'application/ld+json': self._ld = True; self._buf = ''

    def handle_endtag(self, tag):
        if tag == self._t:
            txt = re.sub(r'\s+', ' ', self._buf).strip()
            if tag == 'title': self.d['title'] = txt
            elif tag == 'h1' and not self.d['h1']: self.d['h1'] = txt
            if tag != 'title': self.d['headings'].append(f'{tag}:{txt}')
            self._t = None
        if tag == 'form': self._form = None
        if tag == 'script' and self._ld:
            self._ld = False
            if re.search(r'"@type"\s*:\s*"(Article|BlogPosting|NewsArticle)"', self._buf): self.d['article'] = True

    def handle_data(self, data):
        if self._t or self._ld: self._buf += data
        self.d['words'] += len(data.split())


def local_target(page_route, ref, site):
    u = urlsplit(urljoin('https://akstudio.es' + page_route, ref))
    if u.netloc not in SITE_HOSTS: return None
    return u.path.lstrip('/')


def build(site: Path):
    inv = {'pages': {}, 'files': {}, 'media': [], 'articles': {}, 'tools': [], 'forms': {}, 'links': []}
    for fp in sorted(site.rglob('*')):
        if fp.is_file():
            rel = fp.relative_to(site).as_posix()
            inv['files'][rel] = 'media' if MEDIA.search(rel) else fp.suffix.lstrip('.') or 'other'
    media, tools, links, blog_links = set(), set(), set(), {}
    parsed = {}
    for fp in sorted(site.rglob('*.html')):
        route = file_route(fp.relative_to(site).as_posix())
        p = Parse(); p.feed(fp.read_text(encoding='utf-8', errors='replace')); d = p.d; parsed[route] = d
        inv['pages'][route] = {'lang': d['lang'], 'expected_lang': lang_of(route), 'title': d['title'], 'h1': d['h1'],
                               'headings': d['headings'], 'words': d['words']}
        for ref in d['refs']:
            t = local_target(route, ref, site)
            if t and MEDIA.search(t): media.add(t)
        for f in d['forms']:
            inv['forms'][f'{route}:{f["name"]}'] = f['fields']
        for h in d['hrefs']:
            u = urlsplit(urljoin('https://akstudio.es' + route, h))
            if u.scheme in ('http', 'https') and u.netloc and u.netloc not in SITE_HOSTS:
                url = f'{u.scheme}://{u.netloc}{u.path}'.rstrip('/')
                (tools if TOOL_HOST.search(u.netloc) else links).add(url)
            elif u.netloc in SITE_HOSTS and route.rstrip('/').endswith('blog-list'):
                blog_links.setdefault(lang_of(route), set()).add(u.path or '/')
    for fp in list(site.rglob('*.css')) + list(site.rglob('*.js')):
        base = '/' + fp.relative_to(site).as_posix()
        for ref in re.findall(r'url\(["\']?([^"\')]+)', fp.read_text(encoding='utf-8', errors='replace')) + \
                re.findall(r'["\']([^"\'\s]+\.(?:jpe?g|png|webp|avif|gif|svg|mp4|webm))["\']', fp.read_text(encoding='utf-8', errors='replace')):
            t = local_target(base, ref, site)
            if t and MEDIA.search(t): media.add(t)
    nav = {'/', '/en/', '/ru/', '/contacto', '/en/contacto', '/ru/contacto', '/blog-list', '/en/blog-list', '/ru/blog-list'}
    for route, d in parsed.items():
        linked = sorted(l for l, s in blog_links.items() if route in s)
        if (d['article'] or linked) and route not in nav:
            inv['articles'][route] = {'lang': lang_of(route), 'jsonld_article': d['article'], 'linked_from_blog_list': linked}
    inv['media'] = sorted(m for m in media if m in inv['files'])
    inv['tools'] = sorted(tools); inv['links'] = sorted(links)
    return inv


def load_register(REGISTER=REGISTER):
    if not REGISTER.exists():
        return {}, ['docs/content/CHANGE_REGISTER.json missing']
    data = json.loads(REGISTER.read_text()); errs = []; reg = {}
    for i, e in enumerate(data.get('entries', [])):
        miss = [k for k in REQUIRED_ENTRY_FIELDS if not str(e.get(k, '')).strip()]
        if miss: errs.append(f'register entry {i}: missing {", ".join(miss)}'); continue
        if e['action'] not in ('remove', 'replace', 'modify', 'move'):
            errs.append(f'register entry {i}: invalid action {e["action"]}'); continue
        reg[e['item']] = e
    return reg, errs


def compare(old, new):
    """Return protected-item violations (item id, detail) and informational changes."""
    v, info = [], []
    for r, p in old['pages'].items():
        if r not in new['pages']: v.append((f'page:{r}', 'page removed'))
        elif new['pages'][r]['lang'] != p['lang']: v.append((f'page:{r}', f'language {p["lang"]} -> {new["pages"][r]["lang"]}'))
        else:
            q = new['pages'][r]
            for k in ('title', 'h1'):
                if q[k] != p[k]: info.append(f'page:{r} {k} changed')
            if q['words'] < p['words'] * 0.7: info.append(f'page:{r} text shrank {p["words"]} -> {q["words"]} words')
    for f in old['files']:
        if f not in new['files']: v.append((f'file:{f}', 'file deleted'))
    for m in old['media']:
        if m not in new['media']: v.append((f'media:{m}', 'no longer referenced by any page, style or script'))
    for a, meta in old['articles'].items():
        if a not in new['pages']: v.append((f'article:{a}', 'article removed'))
        elif meta['linked_from_blog_list'] and a not in new['articles']: v.append((f'article:{a}', 'no longer an article / not linked from a blog list'))
        elif meta['linked_from_blog_list'] and not set(meta['linked_from_blog_list']) <= set(new['articles'][a]['linked_from_blog_list']):
            v.append((f'article:{a}', 'removed from a blog list'))
    for t in old['tools']:
        if t not in new['tools']: v.append((f'tool:{t}', 'tool link removed from the whole site'))
    for k, fields in old['forms'].items():
        if k not in new['forms']: v.append((f'form:{k}', 'form removed'))
        elif new['forms'][k] != fields: v.append((f'form:{k}', f'fields changed {fields} -> {new["forms"][k]}'))
    for l in old['links']:
        if l not in new['links']: info.append(f'external link removed: {l}')
    added = [f'page:{r}' for r in new['pages'] if r not in old['pages']] + [f'file:{f}' for f in new['files'] if f not in old['files']] + \
            [f'tool:{t}' for t in new['tools'] if t not in old['tools']] + [f'form:{k}' for k in new['forms'] if k not in old['forms']]
    return v, info, added


def main():
    site = Path(sys.argv[sys.argv.index('--site') + 1]) if '--site' in sys.argv else REPO / 'site'
    cur = build(site)
    if '--update' in sys.argv:
        INV.write_text(json.dumps(cur, indent=1, ensure_ascii=False, sort_keys=True) + '\n')
        print(f'content inventory written: {len(cur["pages"])} pages, {len(cur["files"])} files, {len(cur["media"])} referenced media, '
              f'{len(cur["articles"])} articles, {len(cur["tools"])} tool links, {len(cur["forms"])} forms, {len(cur["links"])} external links')
        return 0
    old = json.loads(INV.read_text())
    reg, reg_errs = load_register(Path(sys.argv[sys.argv.index('--register') + 1]) if '--register' in sys.argv else REGISTER)
    viol, info, added = compare(old, cur)
    fails = [f'{i}: {d}' for i, d in viol if i not in reg] + reg_errs
    approved = [f'{i}: {d} (approved: {reg[i]["action"]}, {reg[i]["approved_by"]}, {reg[i]["date"]})' for i, d in viol if i in reg]
    unused = sorted(set(reg) - {i for i, _ in viol})
    print(f'content: {len(cur["pages"])} pages, {len(cur["files"])} files, {len(cur["media"])} referenced media, {len(cur["articles"])} articles, '
          f'{len(cur["tools"])} tool links, {len(cur["forms"])} forms; {len(fails)} unapproved removals/changes, {len(approved)} approved, '
          f'{len(added)} added, {len(info)} informational changes')
    for f in fails: print('  FAIL', f)
    for a in approved: print('  approved', a)
    for u in unused: print('  register entry not (yet) used:', u)
    for a in added[:30]: print('  added', a)
    for i in info[:30]: print('  info', i)
    return 1 if fails else 0


if __name__ == '__main__':
    sys.exit(main())
