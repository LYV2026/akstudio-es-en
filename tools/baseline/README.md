# Baseline verification tools (local only)

| File | Purpose |
|---|---|
| `live_reference.tsv` | Fingerprints of the 61 production routes and 77 assets (captured 2026-11-29) |
| `netlify_postprocess_emulator.py` | Reproduces Netlify's deploy-time HTML changes (Pretty URLs link rewrite, form attribute removal) |
| `netlify_like_server.py` | Local preview with `_redirects`, pretty URLs, 404 and the emulation. Local only, never a deployment |
| `route_cases.json` + `check_routes.py` | Regression suite: reference routes (+ byte fingerprints), Guanacaste fix, regional trailing-slash 301s, `.html` 301s, 404s, Netlify form schema |

```bash
python3 -I tools/baseline/netlify_like_server.py site 8899 &
python3 -I tools/baseline/check_routes.py http://127.0.0.1:8899 --fingerprints   # expect: 196 checks passed, 0 failed
```
Drop `--fingerprints` once `site/` is intentionally changed; the route, redirect, Guanacaste and form checks must stay green.
