# Preview strategy

Goal: review changes without touching production, without being indexed, and without sending any
data to the production analytics property or to the production contact form.

## 1. Default: local preview (no hosting)

```
python3 -I tools/preview/build_preview.py site dist/preview
python3 -I tools/baseline/netlify_like_server.py dist/preview 8898
```

The preview build is a transformed copy of `site/` (the source is never modified):

- analytics loader removed, inline analytics config neutralised, analytics opt-out flag set;
- `noindex,nofollow` meta tag on every page, `robots.txt` with `Disallow: /`, `X-Robots-Tag: noindex` header;
- Netlify Forms attributes removed and form actions pointed to a disabled anchor, so no submission can reach the production inbox;
- visible "PREVIEW — not production" banner;
- `_redirects` kept so routing behaves like production.

`build_preview.py` verifies all of the above and exits non-zero if anything leaks.

## 2. CI artifacts

Each CI run uploads a QA report with screenshots (mobile / tablet / desktop) of the key pages,
kept 14 days and visible only to people with access to the repository's Actions.

## 3. Hosted preview — only with explicit owner approval

If a shareable URL is ever needed:

- a **new, separate** Netlify project used only for previews — never the production project and never a branch deploy of a production-linked project;
- deploy the **preview build** (`dist/preview`), never `site/`;
- no custom domain, `noindex` (already in the build), analytics and forms disabled (already in the build);
- the free plan has no password protection: treat the URL as unlisted, not private, and share it only with reviewers;
- delete the deploy/project after review.

## 4. Analytics

The production measurement ID must never be loaded in local, CI, preview or internal tools.
Any future staging analytics uses a separate property and is approved first.
