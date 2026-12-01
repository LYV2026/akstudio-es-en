# Content inventory and change register

The redesign may change every file, so byte fingerprints stop being useful. Content preservation is
enforced instead by `tools/qa/content_inventory.py` against `tools/qa/baselines/content_inventory.json`
(generated from the production baseline):

- 51 pages with their language (titles, H1, headings and word counts are tracked for information)
- 141 site files, including every image and video (the 9 currently unused images are preserved)
- 67 images and videos referenced by pages, styles or scripts
- 11 articles (Article pages and regional guides linked from the ES/EN/RU blog lists)
- 5 links to AK Studio tools
- 6 copies of the contact form with their exact field names
- external links (informational)

Any protected item that disappears or changes fails CI unless this register approves it.

## Recording an intentional change

Add an entry to `docs/content/CHANGE_REGISTER.json` in the same commit as the change:

```json
{
  "item": "file:assets/hero-bg.jpg",
  "action": "replace",
  "replacement": "assets/hero-bg.avif + assets/hero-bg-1280.webp (original kept)",
  "reason": "LCP optimisation; same photograph",
  "approved_by": "Owner name",
  "date": "2026-12-05"
}
```

`item` is the exact id printed by the failing check. `action` is `remove`, `replace`, `modify` or
`move`. Entries without `approved_by` fail. Prefer keeping originals and adding optimised derivatives:
that needs no register entry at all.
