# Production deploy archives (kept privately, never committed)

| Role | Netlify deploy | Date | Archive file | SHA-256 | Files |
|---|---|---|---|---|---|
| **Authoritative baseline** (Published) | `6aff9b58dd610c477867638e` | 2026-11-19 | `deploy-6aff9b58dd610c477867638e.zip` | `cc720171312e19b406fe7ce1cc7b094532d273ffb340c3e5b4ffa614e557a16a` | 142 |
| Secondary historical backup only | `6afa9847a5df8ca5683c4cad` | 2026-11-15 | `deploy-6afa9847a5df8ca5683c4cad.zip` | `75aee0aed582d306b9c196c5e076b5d2c2b91698e75b6465c94a2cf415abd222` | 142 |

## Difference between the two (verified by Claude and ChatGPT)
Both pass ZIP integrity checks; 140 files identical, none added or deleted; 2 differ:
- `_redirects`: 2026-11-19 adds two forced rewrites (`/guanacaste-inversion-boutique` and `/guanacaste-inversion-boutique/` → `/guanacaste-inversion-boutique.html 200!`) and removes the earlier `/guanacaste-inversion-boutique → /guanacaste-inversion-boutique/ 301`.
- `guanacaste-inversion-boutique.html`: 2026-11-15 was a 168-byte meta-refresh stub; 2026-11-19 is the full 9,205-byte guide.

This is the Guanacaste routing correction. It must be preserved; `tools/baseline/check_routes.py` fails if it regresses.

## Custody
Both ZIPs are immutable private recovery artifacts held by AK Studio, outside every public repository. Verify with `sha256sum` against the values above before any recovery use.
