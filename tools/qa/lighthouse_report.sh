#!/usr/bin/env bash
# Lighthouse lab report (REPORT ONLY, non-blocking) against the analytics-disabled PREVIEW build.
# Never run Lighthouse against site/ directly or production: site/ contains the production GA tag.
# Usage: tools/qa/lighthouse_report.sh <preview_base_url> <out_dir>
set -euo pipefail
BASE="${1:-http://127.0.0.1:8898}"; OUT="${2:-qa-out/public/lighthouse}"; mkdir -p "$OUT"; OUT="$(cd "$OUT" && pwd)"
QA="$(cd "$(dirname "$0")" && pwd)"
export CHROME_PATH="$(cd "$QA" && node -e "console.log(require('playwright').chromium.executablePath())")"
cd "$QA/lighthouse"
for p in / /en/ /orientacion /guanacaste-inversion-boutique/; do
  name=$(echo "$p" | sed 's#/#_#g'); [ "$name" = "_" ] && name="_home"
  for ff in mobile desktop; do
    extra=(); [ "$ff" = desktop ] && extra=(--preset=desktop)
    npx --no-install lighthouse "$BASE$p" "${extra[@]}" --quiet --output=json --output-path="$OUT/${ff}${name}.json" \
      --only-categories=performance,accessibility,best-practices,seo \
      --blocked-url-patterns='*googletagmanager.com*' --blocked-url-patterns='*google-analytics.com*' \
      --chrome-flags="--headless=new --no-sandbox" || echo "lighthouse failed for $p ($ff)"
  done
done
node -e '
const fs=require("fs"),d=process.argv[1];const rows=[];
for(const f of fs.readdirSync(d).filter(f=>f.endsWith(".json"))){const j=JSON.parse(fs.readFileSync(d+"/"+f));const c=j.categories||{};
rows.push([f.replace(".json",""),...["performance","accessibility","best-practices","seo"].map(k=>c[k]?Math.round(c[k].score*100):"-"),
Math.round(j.audits?.["largest-contentful-paint"]?.numericValue||0),j.audits?.["total-byte-weight"]?.numericValue||0])}
console.log("page | perf | a11y | best | seo | LCP ms (lab) | bytes");rows.forEach(r=>console.log(r.join(" | ")));' "$OUT" | tee "$OUT/summary.txt"
