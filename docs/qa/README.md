# QA gates (Phase 1 — Development Foundations)

Every change on `akstudio-v2` must keep the verified production baseline (commit `10fe075`) intact.
These gates run in CI (`.github/workflows/qa.yml`) and locally (`tools/qa/run_all.sh`).
Nothing here deploys anything; every check runs against a local server.

| Gate | Tool | Fails when |
|---|---|---|
| Secrets & sensitive files | `tools/qa/guard_check.py --history` | a credential pattern appears in the tree or any past commit; a forbidden file type (env files, keys, dumps, backups, spreadsheets, archives, CRM/prospect data, private docs) is committed; a new third-party origin appears in the site HTML |
| Routes & redirects | `tools/baseline/check_routes.py` | any of the 196 production route cases changes: status codes, clean URLs, `.html` variants, trailing slashes, Guanacaste routing, 404s, form registration; with `--fingerprints`, any byte differs from production |
| SEO & multilingual | `tools/qa/seo_i18n_check.py` | a NEW issue appears in canonical, hreflang (targets + reciprocity), sitemap, robots.txt, `lang`, titles, descriptions; a page's SEO snapshot changes |
| Browser | `tools/qa/browser_check.js` | page errors, missing assets, broken internal links, form field drift, new page-level horizontal scroll, new accessibility issues, or performance beyond tolerance (bytes ×1.10, requests +3, CLS +0.05) on mobile / tablet / desktop |
| Preview isolation | `tools/preview/build_preview.py` | the preview build still contains the analytics loader, an active analytics config, Netlify Forms attributes, or lacks `noindex` |
| Dependency audit | `npm audit` in CI | a critical advisory in the QA tooling (high = warning). The website itself has no npm dependencies |
| Self-test | `tools/qa/selftest.py [--browser]` | a gate fails to catch an injected regression (secret, forbidden file, Guanacaste regression, hreflang removal, form field rename, canonical change, deleted page, missing image, overflow) |
| Lighthouse | `tools/qa/lighthouse_report.sh` | never: report only, run on the analytics-disabled preview |

## Baselines

Pre-existing issues in production are recorded, not hidden: `tools/qa/baselines/*.json`.
A gate fails only on a **new** issue or a **worse** count. When a change intentionally improves or
alters a page, re-baseline in the same commit and explain why in the commit message:

```
python3 -I tools/qa/seo_i18n_check.py http://127.0.0.1:8899 --update
node tools/qa/browser_check.js http://127.0.0.1:8899 --update
python3 -I tools/qa/guard_check.py --update-third-party
```

## Run locally

```
tools/qa/run_all.sh            # all gates
tools/qa/run_all.sh --selftest # plus proof that gates catch regressions
```

Requires Python 3.12+, Node 22 and Playwright (`cd tools/qa && npm install && npx playwright install chromium`).
Reports and screenshots go to `qa-out/` (git-ignored).

## Rules

- CI uses `permissions: contents: read`, no secrets, actions pinned to commit SHAs, no persisted credentials.
- Never run analytics-enabled pages through Lighthouse or any external tool; use the preview build.
- Never commit client, CRM or prospect data, credentials, backups or private documents. This repository is public.
