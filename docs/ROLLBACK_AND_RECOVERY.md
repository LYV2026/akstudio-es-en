# Rollback and recovery

Production (akstudio.es) is not deployed from this repository. It is a manually published Netlify
deploy. Every step that touches production is an **owner action** and requires explicit approval.

## Two kinds of recovery content

| | Sanitized production recovery | Historical full recovery |
|---|---|---|
| Source | `site/` at commit `10fe075` (141 files, `baseline/MANIFEST.sha256`) | original production archive, kept privately outside every repository (142 files, `baseline/MANIFEST.original-archive.sha256`, checksums in `baseline/ARCHIVES.md`) |
| Contains the excluded internal note | no | **yes** |
| Use | the only content that may be published | forensics and evidence only; **never publish** |
| Check | `tools/release/verify_publish_dir.py DIR --baseline` | `tools/release/verify_publish_dir.py DIR --historical` (always exits non-zero) |

Both original archives stay private and immutable. Never upload them, or their extracted contents,
to a repository, an artifact or a public location.

## A. Bad commit on akstudio-v2 (no production impact)

```
git revert <commit>           # never force-push, never rewrite history
git push origin akstudio-v2
```

Confirm CI is green. `cd site && sha256sum -c ../baseline/MANIFEST.sha256` proves `site/` is back to the baseline.

## B. Bad production deploy (owner, Netlify UI)

1. Netlify → production site → Deploys.
2. Open the last verified deploy → **Publish deploy**. Instant, no rebuild, no DNS, form or setting change.
3. Verify (section E).

## C. Republish the sanitized baseline (owner)

```
git archive 10fe075 site | tar -x -C /tmp/akstudio-publish
python3 -I tools/release/verify_publish_dir.py /tmp/akstudio-publish/site --baseline
```

Publish the **contents** of that `site` folder (the folder holding `index.html` and `_redirects`) with a
manual deploy on the production project. Never publish the repository root, a `dist/preview` build or
the historical archive: the verifier refuses all three.

## D. Netlify platform settings to confirm before any publish (owner)

The production behaviour these settings produce is verified by the route checks; the settings
themselves are only visible to the owner in the Netlify UI. Record them before the first publish:

- [ ] Production project and deploy: `bespoke-concha-02f35e`, published deploy recorded
- [ ] Deploy method: manual deploy (not linked to this repository); no build command
- [ ] Publish directory = the uploaded folder root (contains `index.html`, `_redirects`)
- [ ] Pretty URLs: enabled (clean URLs and `.html` handling depend on it)
- [ ] Form detection: enabled; form `akstudio-contact` listed; notifications unchanged
- [ ] Asset optimisation / post-processing: values recorded and unchanged
- [ ] Domain, DNS and HTTPS: unchanged

## E. Verify after any rollback or publish

```
python3 -I tools/baseline/check_routes.py https://akstudio.es
```

Expected: all route cases pass. Confirm the form is present on the six contact pages without
submitting it.

## F. Contact form submissions

Submissions live in Netlify Forms and are not affected by a deploy rollback. Before any change to form
markup, the owner exports submissions and keeps the export privately — never in this repository.
