# Files excluded from the GitHub baseline

| File in production archive | SHA-256 | Reason | Where it is preserved | Follow-up |
|---|---|---|---|---|
| `readme-claude-revision.md` (1,326 bytes) | listed in `MANIFEST.original-archive.sha256` | Internal working note from an earlier site revision; not part of the public website and not referenced by any page. Excluded by owner decision (2026-11-29) to keep internal notes out of the public repository. | Only in the private original archive `deploy-6aff9b58dd610c477867638e.zip` | Still publicly served at `https://akstudio.es/readme-claude-revision.md`. Scheduled for removal in the **first approved production change**. |

Effect: `site/` holds 141 files instead of 142. Every other file is byte-identical to the archive (compare `MANIFEST.sha256` with `MANIFEST.original-archive.sha256`: 141 identical lines, 1 excluded).
