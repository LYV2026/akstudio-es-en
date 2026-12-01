# QA gates

Every change on `akstudio-v2` must keep the verified production baseline (commit `10fe075`) and all
existing content intact. The gates run in CI (`.github/workflows/qa.yml`) and locally with one command:

```
tools/qa/run_all.sh              # all gates (same orchestrator as CI: tools/qa/run_gates.py)
tools/qa/run_all.sh --selftest   # plus proof that every gate catches its regression
```

Requires Python 3.12+, Node 22 and the pinned tooling: `cd tools/qa && npm ci --ignore-scripts && npx playwright install chromium`.
Reports go to `qa-out/public/` (git-ignored), including `MODE_REPORT.md`.

## Modes

| | Baseline mode | Redesign mode |
|---|---|---|
| When | `site/` is byte-identical to `baseline/MANIFEST.sha256` | `site/` differs |
| Historical route cases | all 196, including byte fingerprints (must be exactly 196) | behaviour cases (status, redirects, Guanacaste, 404s, forms); fingerprints not applicable |
| Content preservation | manifest + content inventory | content inventory + change register (fails on any unapproved removal) |
| Everything else | same | same |

`MODE_REPORT.md` lists exactly which checks ran in the current mode.

## Gates

| Gate | Tool | Fails when |
|---|---|---|
| Guards | `tools/qa/guard_check.py --history` | a credential pattern is in the tree or any past commit; a forbidden file (env, keys, dumps, backups, spreadsheets, archives, CRM/lead data, private docs) is present; a new third-party origin appears; the original production evidence (manifests, live reference, the 196 route cases) changes; a workflow loses read-only permissions, SHA pinning, `persist-credentials: false`, `npm ci --ignore-scripts` or the artifact review; a lockfile is missing, inconsistent or not from the npm registry with sha512 integrity |
| Second secret scanner | gitleaks v8.30.1, built in CI from a pinned commit, `--redact` | any finding in the full history |
| Routes | `tools/baseline/check_routes.py` | any historical route case changes |
| SEO & languages | `tools/qa/seo_i18n_check.py` | a new canonical / hreflang / sitemap / robots / `lang` / title issue; an existing page's SEO data changes or disappears. New pages are discovered automatically and must meet every rule |
| Links | `tools/qa/links_check.py` | a `_redirects` rule answers wrongly or its destination is not 200; an internal link is broken; an anchor (`#id`) does not exist on its target page |
| Content | `tools/qa/content_inventory.py` | a page, language, file, referenced image/video, article, tool link or form disappears or changes without an approved entry in `docs/content/CHANGE_REGISTER.json` |
| Browser | `tools/qa/browser_check.js` | page errors, missing assets, broken links, form drift, new horizontal scroll, new accessibility issues (new pages: strict rules), performance beyond tolerance, on mobile / tablet / desktop for every discovered page |
| Preview | `tools/preview/build_preview.py`, `tools/qa/preview_isolation_test.js` | the preview still loads analytics, can submit a form by any path, can reach an external API / CRM / analytics endpoint, registers a service worker, or lacks noindex |
| Publish directory | `tools/release/verify_publish_dir.py` | the folder is not a valid sanitized publish root (see `docs/ROLLBACK_AND_RECOVERY.md`) |
| Dependencies | `npm audit` on both pinned tooling folders, each in its own blocking step | any advisory of moderate or higher (see `docs/qa/DEPENDENCIES.md`) |
| Self-test | `tools/qa/selftest.py [--browser]` | a gate does not catch an injected regression |
| Lighthouse | `tools/qa/lighthouse_report.sh` | never: report only, on the analytics-disabled preview |

## Baselines

Pre-existing issues are recorded in `tools/qa/baselines/`; gates fail only on new or worse issues. To
change a baseline on purpose, regenerate it in the same commit and say why in the commit message:

```
python3 -I tools/qa/seo_i18n_check.py http://127.0.0.1:8899 --update
python3 -I tools/qa/links_check.py http://127.0.0.1:8899 --update
node tools/qa/browser_check.js http://127.0.0.1:8899 --update
python3 -I tools/qa/guard_check.py --update-third-party
```

The content inventory baseline is not regenerated to hide a removal: record the change in the
change register instead (see `docs/content/README.md`).

## Public by default

This repository, its CI logs and its artifacts are public. Only `qa-out/public/` is uploaded, after
`tools/qa/artifact_guard.py` has reviewed every file; screenshots are limited to an approved list. Tools never print secret values. Before pushing,
use the local hooks in `docs/qa/PRE_PUSH.md`.
