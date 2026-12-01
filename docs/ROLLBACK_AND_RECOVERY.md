# Rollback and recovery

Production (akstudio.es) is not deployed from this repository. It is a manually published Netlify
deploy. The verified source for it is `site/` at commit `10fe075` on `akstudio-v2`
(manifest: `baseline/MANIFEST.sha256`, live reference: `tools/baseline/live_reference.tsv`).

Every step below that touches production requires explicit owner approval.

## A. Bad commit on akstudio-v2 (no production impact)

```
git revert <commit>           # never force-push, never rewrite history
git push origin akstudio-v2
```

Check that CI is green. To prove `site/` is back to the baseline: `cd site && sha256sum -c ../baseline/MANIFEST.sha256`.

## B. Bad production deploy (owner action in the Netlify UI)

1. Netlify → production site → Deploys.
2. Open the last known-good deploy (the verified baseline deploy, or the newest deploy that passed verification) → **Publish deploy**.
   This is instant, does not rebuild and does not change DNS, forms or settings.
3. Verify (section D).

## C. Last resort: republish from the private archive

The original production ZIP is kept privately (outside this repository) with its SHA-256 recorded
in `baseline/ARCHIVES.md`.

1. Check the ZIP checksum against `baseline/ARCHIVES.md`.
2. Alternatively rebuild the folder from this repository: `git archive 10fe075 site | tar -x` gives the files listed in
   `baseline/MANIFEST.sha256` (the archive additionally holds one file intentionally excluded from GitHub; see `baseline/EXCLUSIONS.md`).
3. Owner uploads the folder with a manual deploy (drag and drop) on the production project.
4. Verify (section D).

Do not change DNS, domains, form settings or environment variables during a rollback.

## D. Verify after any rollback

```
python3 -I tools/baseline/check_routes.py https://akstudio.es
```

Expected: all route cases pass (status codes, clean URLs, Guanacaste routing, 404s, forms).
Then submit nothing through the contact form; confirm only that the form is present on the six pages.

## E. Contact form submissions

Submissions live in Netlify Forms and are not affected by a deploy rollback. Before any change to
form markup, export submissions (owner action) and keep the export privately, never in this repository.
