# Preview strategy

Goal: review changes without touching production, without being indexed, and without sending any
data to the production analytics property or to the production contact form.

## 1. Default: local preview (no hosting)

```
python3 -I tools/preview/build_preview.py site dist/preview
python3 -I tools/baseline/netlify_like_server.py dist/preview 8898
```

The preview build is a transformed copy of `site/` (the source is never modified). Independent layers:

- analytics loader removed, inline analytics config neutralised, analytics opt-out flag set;
- a Content-Security-Policy (meta tag and `_headers`) that only allows the site itself and the reviewed
  font origins: `connect-src 'self'`, `form-action 'none'`, `worker-src 'none'`, no frames or objects;
- a runtime guard, the first script on every page, that blocks every form submission path (button,
  Enter key, `submit()`, `requestSubmit()`, synthetic events), cross-origin or non-GET requests,
  beacons, WebSockets and service-worker registration;
- Netlify Forms attributes removed and form actions pointed to a disabled anchor;
- `noindex,nofollow` on every page, `robots.txt` with `Disallow: /`, `X-Robots-Tag: noindex` header;
- visible "PREVIEW — not production" banner; `_redirects` kept so routing behaves like production.

`build_preview.py` verifies the build statically (including that no analytics, Netlify, CRM or backend
endpoint appears in any file) and refuses an output folder that is, contains or sits inside the source
or the repository. `tools/qa/preview_isolation_test.js` then proves it at runtime in Chromium with
service workers blocked: every page is loaded, every submission and exfiltration path is attempted
(including native browser APIs that bypass the JS guard), and the test fails on any non-GET request,
any request to a non-allowlisted origin, or any navigation after a submission attempt.

## 2. CI artifacts

Each CI run uploads a QA report with screenshots (mobile / tablet / desktop) of key public pages,
kept 14 days. Because the repository is public, artifacts and logs are treated as public: only
`qa-out/public/` is uploaded, after `tools/qa/artifact_guard.py` has reviewed every file (allowed
types only, no credentials, no private references, no personal e-mail addresses).

## 3. Hosted preview — only with explicit owner approval

If a shareable URL is ever needed:

- a **new, separate** Netlify project used only for previews — never the production project and never a branch deploy of a production-linked project;
- deploy the **preview build** (`dist/preview`), never `site/`; it must pass `--verify` and the isolation test first;
- no custom domain, `noindex` (already in the build), analytics and forms disabled (already in the build);
- the free plan has no password protection: treat the URL as unlisted, not private, and share it only with reviewers;
- delete the deploy/project after review.

## 4. Analytics

The production measurement ID must never be loaded in local, CI, preview or internal tools.
Any future staging analytics uses a separate property and is approved first.
