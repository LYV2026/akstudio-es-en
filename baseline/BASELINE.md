# akstudio.es production baseline (sanitized for GitHub)

| | |
|---|---|
| Authoritative source | Netlify production deploy `6aff9b58dd610c477867638e` (**Published**, 2026-11-19), project `bespoke-concha-02f35e`, https://akstudio.es |
| Archive SHA-256 | `cc720171312e19b406fe7ce1cc7b094532d273ffb340c3e5b4ffa614e557a16a` |
| Contents of `site/` | 141 of the archive's 142 published files, **byte-for-byte unmodified**. One file is excluded on purpose (see `EXCLUSIONS.md`). |
| Manifests | `MANIFEST.sha256`: sanitized GitHub baseline (141 files) · `MANIFEST.original-archive.sha256`: the complete original archive (142 files) |
| Verify | `cd site && sha256sum -c ../baseline/MANIFEST.sha256` |
| Archives | see `ARCHIVES.md` (the original ZIPs are kept privately, never in this repository) |

## Verification (2026-11-29, independently confirmed by Claude and ChatGPT)
- 138/138 live reference pages and assets accounted for: 114 identical, 24 identical after Netlify's deploy-time post-processing, 0 missing, 0 unexplained.
- Local Netlify-like preview: 61/61 routes return 200 with HTML byte-identical to production; 0 broken internal links, hreflang targets or page errors; redirects identical to production.
- Route regression suite `tools/baseline/check_routes.py`: 196/196 pass on this baseline. It fails on the 2026-11-15 archive, which proves it guards the Guanacaste routing fix.

## Production behaviour that lives in Netlify, not in these files: preserve
1. **Pretty URLs ON.** The source links to `*.html`; Netlify rewrites them to clean URLs at deploy (e.g. `honorarios-costos.html` → `/honorarios-costos`, form action `/gracias.html` → `/gracias`).
2. **Netlify Forms.** `akstudio-contact` on 6 pages (`/`, `/en/`, `/ru/`, `/contacto`, `/en/contacto`, `/ru/contacto`), registered from `data-netlify="true"` + `netlify-honeypot="bot-field"`. Fields: `form-name, bot-field, full-name, email-address, phone-whatsapp, project-type, message, privacy-acknowledged`. Do not rename fields without re-registering the form.
3. **`site/_redirects`**, including the **Guanacaste routing fix (2026-11-19)**: `/guanacaste-inversion-boutique` and `/guanacaste-inversion-boutique/` both serve the full guide via forced 200 rewrites to `guanacaste-inversion-boutique.html`, with no meta-refresh. EN/RU regional guides 301 to their trailing-slash URL.
4. **Multilingual routes** ES (root) · `/en/` · `/ru/` with their hreflang sets.

## Files kept on purpose pending review (do not delete)
Nine images not referenced by any page (`assets/akstudio-investment-residence*.webp`, `assets/caribe-investment-reference.webp`, `assets/guanacaste-carrillo-beach.webp`, `assets/guanacaste-investment-reference.webp`, `assets/guanacaste-santacruz-beach.webp`, `assets/investment-ak-residence.webp`, `assets/regional/caribe-cahuita.webp`, `assets/regional/pacifico-sur-uvita.webp`), `investment-blog.js`, and the duplicate Guanacaste files (`guanacaste-inversion-boutique.html` = `guanacaste-inversion-boutique/index.html`, both needed by `_redirects`).

## Rules
- `site/` is the reference copy of production. Changes happen in reviewed commits on `akstudio-v2` and must keep `tools/baseline/check_routes.py` green.
- Nothing in this repository is deployed by this branch; `main` is untouched.
- No security plans, CRM records, credentials, backups or internal tool data belong in this repository.
