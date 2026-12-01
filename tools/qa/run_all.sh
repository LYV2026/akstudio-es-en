#!/usr/bin/env bash
# Run every Phase 1 gate locally, the same way CI does. Local only; nothing is deployed.
# Usage: tools/qa/run_all.sh [--selftest]
set -uo pipefail
cd "$(dirname "$0")/../.."
PORT=8899; PPORT=8898; RC=0
step() { echo; echo "=== $1"; }
python3 -I tools/baseline/netlify_like_server.py site $PORT & S1=$!
trap 'kill $S1 ${S2:-} 2>/dev/null' EXIT
sleep 1

step "guards (secrets incl. history, forbidden files, third-party origins, baseline drift)"
python3 -I tools/qa/guard_check.py --history || RC=1

step "routes, redirects, Guanacaste fix, 404s, forms"
if (cd site && sha256sum -c --quiet ../baseline/MANIFEST.sha256 2>/dev/null); then
  python3 -I tools/baseline/check_routes.py http://127.0.0.1:$PORT --fingerprints || RC=1
else
  echo "(site/ differs from the production baseline: byte fingerprints skipped, behaviour checks run)"
  python3 -I tools/baseline/check_routes.py http://127.0.0.1:$PORT || RC=1
fi

step "SEO + multilingual (canonical, hreflang, sitemap, robots, lang, titles)"
python3 -I tools/qa/seo_i18n_check.py http://127.0.0.1:$PORT || RC=1

step "browser: links, assets, forms, responsive, accessibility, performance"
node tools/qa/browser_check.js http://127.0.0.1:$PORT --out qa-out || RC=1

step "isolated preview build (analytics + forms disabled, noindex)"
python3 -I tools/preview/build_preview.py site dist/preview || RC=1

if [ "${1:-}" = "--selftest" ]; then
  step "self-test (gates must fail on injected regressions)"
  python3 -I tools/qa/selftest.py --browser || RC=1
fi
echo; [ $RC -eq 0 ] && echo "ALL QA GATES PASSED" || echo "QA GATES FAILED"
exit $RC
