# Before committing and pushing

This repository is **public**. Anything pushed is visible immediately and may be copied before CI
runs. CI secret scanning detects problems **after** exposure; it cannot prevent it. The only real
protection is to scan before the commit and before the push.

## Mandatory local step

Running the local checks before every commit and push is a **required part of the development
process** for this repository, for every contributor and every automated agent. Git hooks make it
automatic but they are not a security boundary: they live in each clone, can be skipped with
`--no-verify`, and are not installed by `git clone`. CI (repository guards + gitleaks) is the backstop
that detects problems after the push; it cannot prevent exposure. If the hooks are not installed, run
the same commands by hand:

```
python3 -I tools/qa/guard_check.py --staged                     # before each commit
python3 -I tools/qa/guard_check.py --range origin/akstudio-v2..HEAD && python3 -I tools/qa/guard_check.py   # before each push
```

## One-time setup

```
git config core.hooksPath tools/hooks
```

- `tools/hooks/pre-commit` scans the **staged** content (`guard_check.py --staged`): credential
  patterns and forbidden files (env files, keys, dumps, backups, spreadsheets, archives, CRM / lead
  data, private documents, the excluded internal note).
- `tools/hooks/pre-push` scans every object in the commits about to be pushed (`--range`), runs the
  repository guards, and runs gitleaks if it is installed locally.

Findings show the rule, file and line only — never the value.

## Rules

- Never commit client, CRM or prospect data, credentials, `.env` files, backups, production archives
  or private security documents. Keep them in private storage outside every repository.
- Never bypass hooks (`--no-verify`). If a hook is wrong, fix the hook in a reviewed commit.
- Review `git diff --cached` before every commit.

## If something sensitive is pushed

1. Stop. Do not push more commits on top.
2. Tell the owner immediately. Assume the value is compromised: rotation of any credential is an
   owner decision and action.
3. Removing it from history needs owner approval (it rewrites history on a public repository) and
   does not undo the exposure.
